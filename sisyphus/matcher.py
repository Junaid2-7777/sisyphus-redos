"""Reference backtracking matcher: runs a program on a text and counts steps.

Invariant: for any program and text, ``run`` returns what CPython 3.14's ``re`` returns
for the same pattern (match or not, the span, every group span), and the number of
instructions it dispatched on the way. Earlier versions differ in two documented ways,
``\\B`` on the empty string and group spans after a lazy loop (docs/03-regex-dialect.md
section 6); everywhere else every supported version agrees. A step is one instruction dispatched; the count
depends only on the program and the text, never on the machine. The behaviour of each
instruction is specified in docs/05-architecture.md sections 4.3 and 5.6.

This module is the independent check on the analysis, so it must not import
``automaton``, ``ambiguity``, ``witness`` or ``measure``. It shares the program and
nothing else.

There is no recursion. Choice points live on an explicit backtrack stack, and every
change to loop state or capture slots is written to a trail with its old value, so that
backtracking to a choice point restores exactly the state it saw.
"""

from __future__ import annotations

from typing import List, NamedTuple, Optional, Tuple

from sisyphus import limits, syntax
from sisyphus.errors import SisyphusError
from sisyphus.program import (
    ASSERT,
    CHAR,
    JMP,
    LOOP_CHECK,
    LOOP_INIT,
    LOOP_ITER,
    MATCH,
    SAVE,
    SPLIT,
    Program,
)

MODES = ("search", "match", "fullmatch")

Span = Tuple[int, int]

# Marks an unset capture slot or a loop with no recorded iteration start. Positions
# are never negative.
_NONE = -1


class Match(NamedTuple):
    span: Span
    groups: Tuple[Optional[Span], ...]


class RunResult(NamedTuple):
    match: Optional[Match]
    steps: int


class BudgetExceeded(SisyphusError):
    """The run needed more steps than its budget. ``steps`` is the budget: the steps
    actually taken before the run stopped."""

    def __init__(self, steps: int) -> None:
        super().__init__("step budget of %s exhausted" % format(steps, ","))
        self.steps = steps


def run(
    program: Program,
    text: str,
    mode: str = "search",
    budget: int = limits.MAX_STEPS_PER_RUN,
) -> RunResult:
    """Run ``program`` on ``text`` as ``re.search``, ``re.match`` or ``re.fullmatch``
    would. Raises ``BudgetExceeded`` instead of dispatching step ``budget + 1``."""
    _check_arguments(mode, budget)
    state = _State(program)
    starts = range(len(text) + 1) if mode == "search" else (0,)
    steps = 0
    for start in starts:
        match, steps = _attempt(
            program, state, text, start, mode == "fullmatch", steps, budget
        )
        if match is not None:
            return RunResult(match, steps)
    return RunResult(None, steps)


def count_consumptions(
    program: Program,
    text: str,
    mode: str = "search",
    budget: int = limits.MAX_STEPS_PER_RUN,
) -> Tuple[int, ...]:
    """Explore every path, as if no path could match, and return for each position of
    ``text`` how many ``CHAR`` steps succeeded there. This is the matcher's side of
    the path-count agreement with the automaton (docs/05-architecture.md section 4.4).
    Steps and ``budget`` work as in ``run``."""
    _check_arguments(mode, budget)
    state = _State(program)
    starts = range(len(text) + 1) if mode == "search" else (0,)
    consumed = [0] * len(text)
    steps = 0
    for start in starts:
        _, steps = _attempt(
            program, state, text, start, mode == "fullmatch", steps, budget, consumed
        )
    return tuple(consumed)


def _check_arguments(mode: str, budget: int) -> None:
    if mode not in MODES:
        raise ValueError("mode must be one of %s, not %r" % (", ".join(MODES), mode))
    if budget < 0:
        raise ValueError("budget must not be negative, not %d" % budget)


class _State:
    """Capture slots and loop table, shared by every start position of one run.

    An attempt that fails has undone every change it made, by unwinding the trail to
    empty, so the next start position finds the state fresh. Allocating new lists per
    start instead would cost time proportional to the number of groups and loops at
    every position, work that no step pays for.
    """

    def __init__(self, program: Program) -> None:
        self.slots = [_NONE] * (2 * program.group_count)
        self.loop_count = [0] * program.loop_count
        self.loop_last = [_NONE] * program.loop_count
        # LOOP_ITER needs its loop's minimum, which only LOOP_CHECK carries.
        self.loop_min = [0] * program.loop_count
        for instruction in program.instructions:
            if instruction[0] == LOOP_CHECK:
                self.loop_min[instruction[1]] = instruction[2]


def _attempt(
    program: Program,
    state: _State,
    text: str,
    start: int,
    to_end: bool,
    steps: int,
    budget: int,
    consumed: Optional[List[int]] = None,
) -> Tuple[Optional[Match], int]:
    """One attempt at the program from ``start``. Returns the match or ``None``, and
    the step count carried on from earlier start positions. A failed attempt leaves
    ``state`` as it found it. With ``consumed``, every successful ``CHAR`` is counted
    there by position and ``MATCH`` fails, so the attempt explores every path."""
    code = program.instructions
    word = program.word
    length = len(text)
    slots = state.slots
    loop_count = state.loop_count
    loop_last = state.loop_last
    loop_min = state.loop_min
    # (list, index, old value) for every overwrite, in order. Each entry is written by
    # a counted step, so undoing them all costs no more than the steps already taken.
    trail: List[Tuple[List[int], int, int]] = []
    # (program counter, position, trail length) for every choice not yet taken.
    choices: List[Tuple[int, int, int]] = []
    pc = 0
    position = start
    while True:
        if steps >= budget:
            raise BudgetExceeded(steps)
        steps += 1
        instruction = code[pc]
        op = instruction[0]
        failed = False
        if op == CHAR:
            if position < length and instruction[1].contains(ord(text[position])):
                if consumed is not None:
                    consumed[position] += 1
                position += 1
                pc += 1
            else:
                failed = True
        elif op == SPLIT:
            choices.append((instruction[2], position, len(trail)))
            pc = instruction[1]
        elif op == JMP:
            pc = instruction[1]
        elif op == LOOP_CHECK:
            loop = instruction[1]
            count = loop_count[loop]
            maximum = instruction[3]
            if count < instruction[2]:
                pc = instruction[5]
            elif maximum is not None and count >= maximum:
                pc = instruction[6]
            elif instruction[4]:
                choices.append((instruction[6], position, len(trail)))
                pc = instruction[5]
            else:
                choices.append((instruction[5], position, len(trail)))
                pc = instruction[6]
        elif op == LOOP_ITER:
            loop = instruction[1]
            count = loop_count[loop]
            if count >= loop_min[loop]:
                # The empty-iteration rule. Only iterations beyond the minimum check
                # or record where they started; see docs/05-architecture.md 4.3.
                if loop_last[loop] == position:
                    failed = True
                else:
                    trail.append((loop_last, loop, loop_last[loop]))
                    loop_last[loop] = position
            if not failed:
                trail.append((loop_count, loop, count))
                loop_count[loop] = count + 1
                pc += 1
        elif op == LOOP_INIT:
            loop = instruction[1]
            trail.append((loop_count, loop, loop_count[loop]))
            trail.append((loop_last, loop, loop_last[loop]))
            loop_count[loop] = 0
            loop_last[loop] = _NONE
            pc += 1
        elif op == SAVE:
            slot = instruction[1]
            trail.append((slots, slot, slots[slot]))
            slots[slot] = position
            pc += 1
        elif op == ASSERT:
            if _holds(instruction[1], text, position, word):
                pc += 1
            else:
                failed = True
        elif op == MATCH:
            if consumed is not None or (to_end and position != length):
                failed = True
            else:
                return Match((start, position), _groups(slots)), steps
        else:
            raise ValueError("unknown instruction %r" % (instruction,))
        if failed:
            if not choices:
                # The attempt fails. Unwind everything so the next start position
                # sees fresh state.
                _undo(trail, 0)
                return None, steps
            pc, position, keep = choices.pop()
            _undo(trail, keep)


def _undo(trail: List[Tuple[List[int], int, int]], keep: int) -> None:
    while len(trail) > keep:
        target, index, old = trail.pop()
        target[index] = old


def _holds(kind: str, text: str, position: int, word) -> bool:
    length = len(text)
    if kind == syntax.BOS:
        return position == 0
    if kind == syntax.EOS:
        return position == length
    if kind == syntax.DOLLAR:
        return position == length or (
            position == length - 1 and text[position] == "\n"
        )
    if kind == syntax.LINE_START:
        return position == 0 or text[position - 1] == "\n"
    if kind == syntax.LINE_END:
        return position == length or text[position] == "\n"
    before = position > 0 and word.contains(ord(text[position - 1]))
    after = position < length and word.contains(ord(text[position]))
    if kind == syntax.WORD_BOUNDARY:
        return before != after
    if kind == syntax.NOT_WORD_BOUNDARY:
        # On the empty string this holds, as in CPython 3.14; earlier versions
        # refuse \B there (docs/03-regex-dialect.md section 6).
        return before == after
    raise ValueError("unknown assertion kind %r" % (kind,))


def _groups(slots: List[int]) -> Tuple[Optional[Span], ...]:
    groups: List[Optional[Span]] = []
    for index in range(0, len(slots), 2):
        group_start, group_end = slots[index], slots[index + 1]
        if group_start == _NONE or group_end == _NONE:
            groups.append(None)
        else:
            groups.append((group_start, group_end))
    return tuple(groups)
