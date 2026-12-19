"""Syntax tree -> program for the reference matcher and the analysis.

Invariant: every quantifier, whatever its spelling, compiles to the one loop shape
below, so the empty-iteration rule lives in a single instruction, ``LOOP_ITER``. The
program does what CPython's ``re`` does for the same pattern; nothing is simplified,
reordered or unrolled. The encoding is specified in docs/05-architecture.md section 4.3.

```
      LOOP_INIT  L
head: LOOP_CHECK L, min, max, greedy, body, exit
body: LOOP_ITER  L
      <body instructions>
      JMP head
exit:
```

The analysis program (``analysis=True``) is the one exception, and it only adds paths:
a counted loop, one whose count needs a counter, is written out as copies of its body,
or widened to ``*`` or ``+`` once there are too many copies (docs/05-architecture.md
sections 4.3 and 6.3). The automaton needs finite control, which a counter would break.

Compilation uses an explicit work stack, never recursion, so a tree at the nesting
limit compiles on any interpreter.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from sisyphus import limits, syntax
from sisyphus.charset import CharSet, word_class
from sisyphus.errors import AnalysisBudgetExceeded, TooLarge

CHAR = "CHAR"
SPLIT = "SPLIT"
JMP = "JMP"
ASSERT = "ASSERT"
SAVE = "SAVE"
LOOP_INIT = "LOOP_INIT"
LOOP_CHECK = "LOOP_CHECK"
LOOP_ITER = "LOOP_ITER"
MATCH = "MATCH"
# Only in analysis programs: one written-out iteration of a counted loop. A mandatory
# one is below the loop's minimum, so the empty-iteration rule does not apply to it.
ITER_MANDATORY = "ITER_MANDATORY"
ITER_OPTIONAL = "ITER_OPTIONAL"

Instruction = Tuple[object, ...]


@dataclass(frozen=True)
class Program:
    instructions: Tuple[Instruction, ...]
    group_count: int
    loop_count: int
    # The characters \b and \B count as word characters: \w under the pattern's flags.
    word: CharSet
    # Analysis programs only: ids of the counted loops analysed as * or +, which makes
    # the automaton allow more paths than the matcher takes.
    widened: Tuple[int, ...] = ()


# Work-stack entries. A tree node is compiled by pushing smaller tasks; the tasks that
# are not nodes emit instructions whose addresses are only known once the code before
# them exists.
_NODE = "node"
_EMIT = "emit"
_ALT_SPLIT = "alt split"
_ALT_JUMP = "alt jump"
_ALT_END = "alt end"
_LOOP_START = "loop start"
_LOOP_END = "loop end"
_COPY_START = "copy start"
_COPY_SPLIT = "copy split"
_COPIES_END = "copies end"
_COPY_LOOP_END = "copy loop end"

# How the analysis program compiles a loop.
_NATURAL = "natural"
_WRITTEN_OUT = "written out"
_WIDENED = "widened"


def build_program(parsed: syntax.ParsedPattern, analysis: bool = False) -> Program:
    """Compile a parsed pattern: the exact program, or with ``analysis`` the analysis
    program. Raises ``TooLarge`` if the exact program would be longer than
    ``limits.MAX_PROGRAM_SIZE`` instructions, and ``AnalysisBudgetExceeded`` if the
    analysis program would be, or if a counted loop can be neither written out nor
    widened."""
    plan = _plan_loops(parsed.tree) if analysis else []
    # Instructions are lists while addresses are being patched in, tuples afterwards.
    code: List[list] = []
    loop_count = 0
    tasks: List[tuple] = [(_NODE, parsed.tree)]
    while tasks:
        if analysis and len(code) > limits.MAX_PROGRAM_SIZE:
            # Checked as it grows: written-out copies could make it far larger than
            # the pattern, and the size it would have reached is not needed.
            raise AnalysisBudgetExceeded(
                limits.LIMIT_NAMES["MAX_PROGRAM_SIZE"], len(code), limits.MAX_PROGRAM_SIZE
            )
        task = tasks.pop()
        kind = task[0]
        if kind == _NODE:
            tasks.extend(reversed(_expand(task[1], code)))
        elif kind == _EMIT:
            code.append(list(task[1]))
        elif kind == _ALT_SPLIT:
            # The second target is the next option, known once this one is compiled.
            alternation = task[1]
            alternation["split"] = len(code)
            code.append([SPLIT, len(code) + 1, None])
        elif kind == _ALT_JUMP:
            alternation = task[1]
            alternation["jumps"].append(len(code))
            code.append([JMP, None])
            code[alternation["split"]][2] = len(code)
        elif kind == _ALT_END:
            for jump in task[1]["jumps"]:
                code[jump][1] = len(code)
        elif kind == _LOOP_START:
            loop, repeat = task[1], task[2]
            loop["id"] = loop_count
            loop_count += 1
            how = plan[loop["id"]] if analysis else _NATURAL
            if how == _WRITTEN_OUT:
                # The body's loops are numbered from here in every copy.
                loop["first inner id"] = loop_count
                code.append([LOOP_INIT, loop["id"]])
                tasks.extend(reversed(_written_out(loop, repeat)))
                continue
            minimum, maximum = repeat.min, repeat.max
            if how == _WIDENED:
                minimum, maximum = min(minimum, 1), None
            code.append([LOOP_INIT, loop["id"]])
            loop["head"] = len(code)
            code.append(
                [LOOP_CHECK, loop["id"], minimum, maximum, repeat.greedy,
                 len(code) + 1, None]
            )
            code.append([LOOP_ITER, loop["id"]])
            tasks.extend([(_LOOP_END, loop), (_NODE, repeat.body)])
        elif kind == _LOOP_END:
            loop = task[1]
            code.append([JMP, loop["head"]])
            code[loop["head"]][6] = len(code)
        elif kind == _COPY_START:
            loop, opcode = task[1], task[2]
            loop_count = loop["first inner id"]
            code.append([opcode, loop["id"]])
        elif kind == _COPY_SPLIT:
            # The way out is patched in once the last copy is compiled.
            loop = task[1]
            loop["exits"].append(len(code))
            code.append([SPLIT, len(code) + 1, None] if loop["greedy"]
                        else [SPLIT, None, len(code) + 1])
        elif kind == _COPY_LOOP_END:
            loop = task[1]
            code.append([JMP, loop["exits"][-1]])
        else:  # _COPIES_END
            loop = task[1]
            for split in loop["exits"]:
                code[split][2 if loop["greedy"] else 1] = len(code)
    code.append([MATCH])
    if analysis and len(code) > limits.MAX_PROGRAM_SIZE:
        raise AnalysisBudgetExceeded(
            limits.LIMIT_NAMES["MAX_PROGRAM_SIZE"], len(code), limits.MAX_PROGRAM_SIZE
        )
    # Checked once at the end so the message gives the real size. A pattern within the
    # length limit compiles to a few instructions per character at most, so building
    # first costs little.
    if len(code) > limits.MAX_PROGRAM_SIZE:
        raise TooLarge(
            limits.LIMIT_NAMES["MAX_PROGRAM_SIZE"], len(code), limits.MAX_PROGRAM_SIZE
        )
    return Program(
        instructions=tuple(tuple(instruction) for instruction in code),
        group_count=parsed.group_count,
        loop_count=loop_count,
        word=word_class(ascii_only="a" in parsed.flags),
        widened=tuple(
            loop for loop, how in enumerate(plan) if how == _WIDENED
        ),
    )


def _written_out(loop: dict, repeat: syntax.Repeat) -> List[tuple]:
    """The tasks that write out a counted loop, after its ``LOOP_INIT``.

    ```
          ITER_MANDATORY L      once per mandatory iteration, each followed by the body
          <body>
          SPLIT body_k, exit    once per optional iteration (lazy: SPLIT exit, body_k)
    body_k: ITER_OPTIONAL L
          <body>
    exit:
    ```

    With no maximum, the optional iterations are one loop instead:
    ``head: SPLIT body, exit``, ``body: ITER_OPTIONAL L``, the body, ``JMP head``.
    """
    loop["greedy"] = repeat.greedy
    loop["exits"] = []
    steps: List[tuple] = []
    for _ in range(repeat.min):
        steps += [(_COPY_START, loop, ITER_MANDATORY), (_NODE, repeat.body)]
    optional = (repeat.max - repeat.min) if repeat.max is not None else 1
    for _ in range(optional):
        steps += [(_COPY_SPLIT, loop), (_COPY_START, loop, ITER_OPTIONAL),
                  (_NODE, repeat.body)]
    if repeat.max is None:
        steps.append((_COPY_LOOP_END, loop))
    steps.append((_COPIES_END, loop))
    return steps


def _plan_loops(tree: syntax.Node) -> List[str]:
    """How the analysis program compiles each loop, indexed by loop id.

    Loop ids follow the order in which ``LOOP_INIT`` is emitted, which is the pre-order
    of ``Repeat`` nodes, so a walk in the same order meets loop ``k`` k-th. A counted
    loop costs the body copies it writes out times the copies of every written-out loop
    around it; it is written out while the running total stays within
    ``MAX_COUNTED_COPIES``, and otherwise widened if every iteration must consume a
    character. If one need not, widening could lose real paths, so the analysis stops.
    """
    can_be_empty = _nullable(tree)
    plan: List[str] = []
    total = 0
    # (node, copies of the enclosing written-out loops)
    pending: List[Tuple[syntax.Node, int]] = [(tree, 1)]
    while pending:
        node, multiplier = pending.pop()
        if isinstance(node, syntax.Repeat):
            if _is_natural(node):
                plan.append(_NATURAL)
            else:
                copies = node.max if node.max is not None else node.min + 1
                if total + copies * multiplier <= limits.MAX_COUNTED_COPIES:
                    total += copies * multiplier
                    plan.append(_WRITTEN_OUT)
                    multiplier *= copies
                elif not can_be_empty[id(node.body)]:
                    plan.append(_WIDENED)
                else:
                    raise AnalysisBudgetExceeded(
                        limits.LIMIT_NAMES["MAX_COUNTED_COPIES"],
                        total + copies * multiplier,
                        limits.MAX_COUNTED_COPIES,
                    )
        pending.extend((child, multiplier) for child in reversed(_children(node)))
    return plan


def widened_bound(tree: syntax.Node) -> Optional[int]:
    """The largest count that a widened counted loop of the analysis program stands
    for (its maximum, or its minimum plus one if unbounded), or None if no loop is
    widened. Past strings of about this length the exact program can behave unlike
    the widened one: ``a+a{0,1000}b`` is quadratic up to length 1000 and linear after.
    Raises ``AnalysisBudgetExceeded`` exactly as ``build_program`` with ``analysis``
    does."""
    plan = _plan_loops(tree)
    repeats: List[syntax.Repeat] = []
    # The same pre-order as _plan_loops, which makes one plan entry per Repeat.
    pending: List[syntax.Node] = [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, syntax.Repeat):
            repeats.append(node)
        pending.extend(reversed(_children(node)))
    largest: Optional[int] = None
    for repeat, how in zip(repeats, plan):
        if how == _WIDENED:
            copies = repeat.max if repeat.max is not None else repeat.min + 1
            largest = copies if largest is None else max(largest, copies)
    return largest


def _is_natural(repeat: syntax.Repeat) -> bool:
    """True if the ε-walk can tell everything the loop's count decides: whether it is
    0 (just initialised) or at least 1, which settles any minimum of 0 or 1 and any
    maximum of 0, 1 or none."""
    return repeat.min <= 1 and (repeat.max is None or repeat.max <= 1)


def _children(node: syntax.Node) -> Tuple[syntax.Node, ...]:
    if isinstance(node, syntax.Cat):
        return tuple(node.items)
    if isinstance(node, syntax.Alt):
        return tuple(node.options)
    if isinstance(node, (syntax.Group, syntax.Repeat)):
        return (node.body,)
    return ()


def _nullable(tree: syntax.Node) -> Dict[int, bool]:
    """Whether each node, keyed by ``id``, can match the empty string. Every assertion
    counts as able to, which errs towards stopping the analysis rather than widening."""
    result: Dict[int, bool] = {}
    # Post-order without recursion: a node is visited again once its children are done.
    pending: List[Tuple[syntax.Node, bool]] = [(tree, False)]
    while pending:
        node, children_done = pending.pop()
        children = _children(node)
        if not children_done and children:
            pending.append((node, True))
            pending.extend((child, False) for child in children)
            continue
        if isinstance(node, syntax.Char):
            empty = False
        elif isinstance(node, syntax.Cat):
            empty = all(result[id(item)] for item in children)
        elif isinstance(node, syntax.Alt):
            empty = any(result[id(option)] for option in children)
        elif isinstance(node, syntax.Repeat):
            empty = node.min == 0 or result[id(node.body)]
        elif isinstance(node, syntax.Group):
            empty = result[id(node.body)]
        else:  # Empty, Assert
            empty = True
        result[id(node)] = empty
    return result


def _expand(node: syntax.Node, code: List[list]) -> List[tuple]:
    """Emit what ``node`` can emit at once and return the tasks for the rest, in the
    order they must run."""
    if isinstance(node, syntax.Empty):
        return []
    if isinstance(node, syntax.Char):
        code.append([CHAR, node.charset])
        return []
    if isinstance(node, syntax.Assert):
        code.append([ASSERT, node.kind])
        return []
    if isinstance(node, syntax.Cat):
        return [(_NODE, item) for item in node.items]
    if isinstance(node, syntax.Group):
        if node.index is None:
            return [(_NODE, node.body)]
        code.append([SAVE, 2 * node.index - 2])
        return [(_NODE, node.body), (_EMIT, (SAVE, 2 * node.index - 1))]
    if isinstance(node, syntax.Alt):
        alternation: dict = {"jumps": []}
        steps: List[tuple] = []
        for option in node.options[:-1]:
            steps += [(_ALT_SPLIT, alternation), (_NODE, option), (_ALT_JUMP, alternation)]
        steps += [(_NODE, node.options[-1]), (_ALT_END, alternation)]
        return steps
    if isinstance(node, syntax.Repeat):
        # The loop start emits the rest, since what follows depends on how the loop
        # is compiled.
        return [(_LOOP_START, {}, node)]
    raise TypeError("not a syntax node: %r" % (node,))
