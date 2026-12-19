"""Analysis program -> automaton T, whose paths are the matcher's partial paths.

Invariant: for every text, the paths of ``T`` labelled with the text's first ``i``
characters correspond one to one with the partial paths the reference matcher can be on
after consuming them (docs/04-theory.md section 4). Where the analysis program
over-approximates (a widened counted loop, ``$`` without flag ``m``) every matcher path
still has its own path in ``T``, and ``T`` may have more. ``count_consumptions`` states
the correspondence in a form a test can check against ``matcher.count_consumptions``.

A state is a way of arriving at a ``CHAR``: its instruction, the character set it will
accept once look-ahead constraints on the way are applied, and a copy number. Copies
keep two ε-paths from one source to the same place as two paths, which is what makes
``(a+)+`` exponential. The construction is in docs/05-architecture.md section 5.2.

Every walk uses an explicit stack, and both the number of ε-paths from one point and
the number of states are capped, so construction ends on any program. Its work is
charged to three budgets: walk steps, transition checks and character set work.
"""

from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Tuple

from sisyphus import limits, syntax
from sisyphus.budget import Budget
from sisyphus.charset import CharSet, SetOperations
from sisyphus.errors import AnalysisBudgetExceeded
from sisyphus.program import (
    ASSERT,
    CHAR,
    ITER_MANDATORY,
    ITER_OPTIONAL,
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

ANY = CharSet.ANY
_NOTHING = CharSet()
_NEWLINE = CharSet.of("\n")


class State(NamedTuple):
    # Address of the CHAR instruction, or None for the search-mode RETRY state.
    instruction: Optional[int]
    charset: CharSet
    copy: int


class Transition(NamedTuple):
    target: int
    label: CharSet


class Accept(NamedTuple):
    """After the owner consumes a character in ``label`` (``None`` for the program
    start), an ε-path reaches ``MATCH`` if the next character is in ``next_chars``, or
    if the input ends there and ``at_end`` is true."""

    label: Optional[CharSet]
    next_chars: CharSet
    at_end: bool


class Automaton(NamedTuple):
    states: Tuple[State, ...]
    # Per state, in priority order.
    transitions: Tuple[Tuple[Transition, ...], ...]
    # One entry per ε-path from the program start, in priority order; RETRY last.
    initial: Tuple[int, ...]
    accepts: Tuple[Tuple[Accept, ...], ...]
    initial_accepts: Tuple[Accept, ...]
    retry: Optional[int]


class _Side(NamedTuple):
    """What the character on one side of the current position must be: one in
    ``chars``, or no character at all (start or end of the string) if ``edge``."""

    chars: CharSet
    edge: bool

    def narrow(self, other: _Side, operations: SetOperations) -> _Side:
        return _Side(operations.intersect(self.chars, other.chars), self.edge and other.edge)

    def possible(self) -> bool:
        return self.edge or not self.chars.is_empty()


_UNCONSTRAINED = _Side(ANY, True)
_EDGE_ONLY = _Side(_NOTHING, True)
_NEWLINE_OR_EDGE = _Side(_NEWLINE, True)


class _PathEnd(NamedTuple):
    """Where one ε-path ends: at a ``CHAR`` (``instruction`` is its address) or at
    ``MATCH`` (``instruction`` is ``None``), with what it requires of the characters
    before and after the position."""

    instruction: Optional[int]
    before: _Side
    after: _Side


def build_automaton(program: Program, mode: str) -> Automaton:
    """Build ``T`` for an analysis program. Raises ``AnalysisBudgetExceeded`` past
    ``MAX_EPSILON_PATHS`` ε-paths from one point, ``MAX_AUTOMATON_STATES`` states,
    ``MAX_EPSILON_STEPS`` walk steps, ``MAX_TRANSITION_CHECKS`` transition checks or
    ``MAX_CHARSET_WORK`` units of character set work."""
    if mode not in MODES:
        raise ValueError("mode must be one of %s, not %r" % (", ".join(MODES), mode))
    operations = SetOperations(Budget("MAX_CHARSET_WORK"))
    checks = Budget("MAX_TRANSITION_CHECKS")
    walks = _Walks(program, operations)
    states: List[State] = []
    transitions: List[Tuple[Transition, ...]] = []
    accepts: List[Tuple[Accept, ...]] = []
    state_ids: Dict[Tuple[int, CharSet, int], int] = {}

    def make_room() -> None:
        # >=, not ==: RETRY is added outside state_id, so the count can pass the limit
        # by one between calls.
        if len(states) >= limits.MAX_AUTOMATON_STATES:
            raise AnalysisBudgetExceeded(
                limits.LIMIT_NAMES["MAX_AUTOMATON_STATES"],
                len(states) + 1,
                limits.MAX_AUTOMATON_STATES,
            )

    def state_id(instruction: int, charset: CharSet, copy: int) -> int:
        key = (instruction, charset, copy)
        found = state_ids.get(key)
        if found is None:
            make_room()
            found = len(states)
            state_ids[key] = found
            states.append(State(instruction, charset, copy))
        return found

    def edges_from(
        start: int, consumed: Optional[CharSet]
    ) -> Tuple[List[Tuple[int, Optional[CharSet]]], List[Accept]]:
        """Targets and accepts of the ε-paths from ``start``, after a character in
        ``consumed``, or at the start of the string if ``consumed`` is None. Each
        arrival at the same instruction with the same set takes the next copy."""
        edges: List[Tuple[int, Optional[CharSet]]] = []
        found_accepts: List[Accept] = []
        copies_used: Dict[Tuple[int, CharSet], int] = {}
        for end in walks.from_address(start):
            checks.spend()
            if consumed is None:
                if not end.before.edge:
                    continue
                label: Optional[CharSet] = None
            else:
                label = operations.intersect(consumed, end.before.chars)
                if label.is_empty():
                    continue
            if end.instruction is None:
                found_accepts.append(Accept(label, end.after.chars, end.after.edge))
                continue
            charset = operations.intersect(
                program.instructions[end.instruction][1], end.after.chars
            )
            if charset.is_empty():
                continue
            arrival = (end.instruction, charset)
            copy = copies_used.get(arrival, 0) + 1
            copies_used[arrival] = copy
            edges.append((state_id(end.instruction, charset, copy), label))
        return edges, found_accepts

    start_edges, initial_accepts = edges_from(0, None)
    initial = [target for target, _ in start_edges]
    retry: Optional[int] = None
    if mode == "search":
        make_room()
        retry = len(states)
        states.append(State(None, ANY, 1))
        initial.append(retry)
    # Breadth-first: states are numbered in the order they are discovered, and every
    # state is reachable from the start.
    next_state = 0
    while next_state < len(states):
        state = states[next_state]
        if next_state == retry:
            edges, found_accepts = edges_from(0, ANY)
            edges.append((retry, ANY))
        else:
            edges, found_accepts = edges_from(state.instruction + 1, state.charset)
        transitions.append(tuple(Transition(target, label) for target, label in edges))
        accepts.append(tuple(found_accepts))
        next_state += 1
    return Automaton(
        states=tuple(states),
        transitions=tuple(transitions),
        initial=tuple(initial),
        accepts=tuple(accepts),
        initial_accepts=tuple(initial_accepts),
        retry=retry,
    )


def count_consumptions(automaton: Automaton, text: str) -> Tuple[int, ...]:
    """For each position ``i`` of ``text``, the number of paths of ``T`` labelled
    ``text[:i]`` that end in a state other than RETRY whose set contains ``text[i]``:
    the matcher's successful ``CHAR`` steps at ``i``, if ``T`` is right."""
    paths: Dict[int, int] = {}
    for state in automaton.initial:
        paths[state] = paths.get(state, 0) + 1
    result: List[int] = []
    for character in text:
        code_point = ord(character)
        consumed = 0
        following: Dict[int, int] = {}
        for state in sorted(paths):
            count = paths[state]
            if state != automaton.retry and automaton.states[state].charset.contains(
                code_point
            ):
                consumed += count
            for transition in automaton.transitions[state]:
                if transition.label.contains(code_point):
                    following[transition.target] = (
                        following.get(transition.target, 0) + count
                    )
        result.append(consumed)
        paths = following
    return tuple(result)


class _Walks:
    """The ε-paths from each program address, worked out once per address. They do
    not depend on where the walk came from: the source only filters them, by what it
    allows before the position."""

    def __init__(self, program: Program, operations: SetOperations) -> None:
        self._program = program
        self._operations = operations
        # Shared by every walk of one automaton.
        self._steps = Budget("MAX_EPSILON_STEPS")
        self._loop_bounds: Dict[int, Tuple[int, Optional[int]]] = {}
        for instruction in program.instructions:
            if instruction[0] == LOOP_CHECK:
                minimum, maximum = instruction[2], instruction[3]
                if minimum > 1 or (maximum is not None and maximum > 1):
                    # The walk can only tell a count of 0 from one of 1 or more.
                    raise ValueError("not an analysis program: %r" % (instruction,))
                self._loop_bounds[instruction[1]] = (minimum, maximum)
        self._word = program.word
        self._not_word = program.word.negate()
        self._cache: Dict[int, Tuple[_PathEnd, ...]] = {}

    def from_address(self, start: int) -> Tuple[_PathEnd, ...]:
        code = self._program.instructions
        # A JMP changes nothing a walk carries, so walks that differ only by the jumps
        # before them are the same walk. Every option of an alternation ends with a JMP
        # to the same place, and this lets them share it.
        for _ in range(len(code)):
            if code[start][0] != JMP:
                break
            start = code[start][1]
        found = self._cache.get(start)
        if found is None:
            found = self._walk(start)
            self._cache[start] = found
        return found

    def _walk(self, start: int) -> Tuple[_PathEnd, ...]:
        """Depth-first, in priority order. ``fresh`` holds loops initialised on this
        path that have not begun an iteration, so their count is 0; any other loop
        met here has count 1 or more. ``started`` holds loops that began an optional
        iteration on this path, which is at this position: a second would be empty,
        and the empty-iteration rule refuses it (docs/04-theory.md section 3.1)."""
        code = self._program.instructions
        ends: List[_PathEnd] = []
        paths = 0
        empty: frozenset = frozenset()
        # (address, fresh, started, before, after); popped last-in first-out, so the
        # preferred branch is pushed last.
        pending: List[tuple] = [(start, empty, empty, _UNCONSTRAINED, _UNCONSTRAINED)]
        while pending:
            pc, fresh, started, before, after = pending.pop()
            while True:
                self._steps.spend()
                instruction = code[pc]
                op = instruction[0]
                if op == CHAR or op == MATCH:
                    ends.append(_PathEnd(pc if op == CHAR else None, before, after))
                    break
                if op == SPLIT:
                    pending.append((instruction[2], fresh, started, before, after))
                    pc = instruction[1]
                elif op == JMP:
                    pc = instruction[1]
                elif op == SAVE:
                    pc += 1
                elif op == LOOP_INIT:
                    fresh = fresh | {instruction[1]}
                    started = started - {instruction[1]}
                    # Building the new sets copies every loop they hold.
                    self._steps.spend(len(fresh) + len(started))
                    pc += 1
                elif op == LOOP_CHECK:
                    loop, minimum, maximum, greedy, body, leave = instruction[1:7]
                    count_is_zero = loop in fresh
                    if minimum == 1 and count_is_zero:
                        pc = body
                    elif maximum == 0 or (maximum == 1 and not count_is_zero):
                        pc = leave
                    else:
                        first, second = (body, leave) if greedy else (leave, body)
                        pending.append((second, fresh, started, before, after))
                        pc = first
                elif op == LOOP_ITER:
                    loop = instruction[1]
                    mandatory = loop in fresh and self._loop_bounds[loop][0] == 1
                    fresh = fresh - {loop}
                    if not mandatory:
                        if loop in started:
                            break
                        started = started | {loop}
                    self._steps.spend(len(fresh) + len(started))
                    pc += 1
                elif op == ITER_MANDATORY:
                    pc += 1
                elif op == ITER_OPTIONAL:
                    loop = instruction[1]
                    if loop in started:
                        break
                    started = started | {loop}
                    self._steps.spend(len(fresh) + len(started))
                    pc += 1
                elif op == ASSERT:
                    branches = self._assertion(instruction[1])
                    live = []
                    for need_before, need_after in branches:
                        narrowed_before = before.narrow(need_before, self._operations)
                        narrowed_after = after.narrow(need_after, self._operations)
                        if narrowed_before.possible() and narrowed_after.possible():
                            live.append((narrowed_before, narrowed_after))
                    if not live:
                        break
                    for narrowed_before, narrowed_after in reversed(live[1:]):
                        pending.append(
                            (pc + 1, fresh, started, narrowed_before, narrowed_after)
                        )
                    before, after = live[0]
                    pc += 1
                else:
                    raise ValueError("unknown instruction %r" % (instruction,))
            # Every path counts once it ends, whether it arrived or died.
            paths += 1
            if paths > limits.MAX_EPSILON_PATHS:
                raise AnalysisBudgetExceeded(
                    limits.LIMIT_NAMES["MAX_EPSILON_PATHS"],
                    paths,
                    limits.MAX_EPSILON_PATHS,
                )
        return tuple(ends)

    def _assertion(self, kind: str) -> Tuple[Tuple[_Side, _Side], ...]:
        """What an assertion requires of the characters before and after the
        position, as alternatives that no pair of characters satisfies twice."""
        if kind == syntax.BOS:
            return ((_EDGE_ONLY, _UNCONSTRAINED),)
        if kind == syntax.EOS:
            return ((_UNCONSTRAINED, _EDGE_ONLY),)
        if kind == syntax.LINE_START:
            return ((_NEWLINE_OR_EDGE, _UNCONSTRAINED),)
        if kind in (syntax.LINE_END, syntax.DOLLAR):
            # For DOLLAR this over-approximates: the real rule also wants the newline
            # to be the last character.
            return ((_UNCONSTRAINED, _NEWLINE_OR_EDGE),)
        word = _Side(self._word, False)
        not_word = _Side(self._not_word, True)
        if kind == syntax.WORD_BOUNDARY:
            return ((word, not_word), (not_word, word))
        if kind == syntax.NOT_WORD_BOUNDARY:
            return ((word, word), (not_word, not_word))
        raise ValueError("unknown assertion kind %r" % (kind,))
