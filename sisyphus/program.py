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

Compilation uses an explicit work stack, never recursion, so a tree at the nesting
limit compiles on any interpreter.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

from sisyphus import limits, syntax
from sisyphus.charset import CharSet, word_class
from sisyphus.errors import TooLarge

CHAR = "CHAR"
SPLIT = "SPLIT"
JMP = "JMP"
ASSERT = "ASSERT"
SAVE = "SAVE"
LOOP_INIT = "LOOP_INIT"
LOOP_CHECK = "LOOP_CHECK"
LOOP_ITER = "LOOP_ITER"
MATCH = "MATCH"

Instruction = Tuple[object, ...]


@dataclass(frozen=True)
class Program:
    instructions: Tuple[Instruction, ...]
    group_count: int
    loop_count: int
    # The characters \b and \B count as word characters: \w under the pattern's flags.
    word: CharSet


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


def build_program(parsed: syntax.ParsedPattern) -> Program:
    """Compile a parsed pattern. Raises ``TooLarge`` if the program would be longer
    than ``limits.MAX_PROGRAM_SIZE`` instructions."""
    # Instructions are lists while addresses are being patched in, tuples afterwards.
    code: List[list] = []
    loop_count = 0
    tasks: List[tuple] = [(_NODE, parsed.tree)]
    while tasks:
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
            code.append([LOOP_INIT, loop["id"]])
            loop["head"] = len(code)
            code.append(
                [LOOP_CHECK, loop["id"], repeat.min, repeat.max, repeat.greedy,
                 len(code) + 1, None]
            )
            code.append([LOOP_ITER, loop["id"]])
        else:  # _LOOP_END
            loop = task[1]
            code.append([JMP, loop["head"]])
            code[loop["head"]][6] = len(code)
    code.append([MATCH])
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
    )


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
        loop: dict = {}
        return [(_LOOP_START, loop, node), (_NODE, node.body), (_LOOP_END, loop)]
    raise TypeError("not a syntax node: %r" % (node,))
