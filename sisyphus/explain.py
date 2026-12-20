"""Show the parser's tree and the exact program without executing either.

The listing only uses validated input. Spans count characters in the original
text even when a displayed character needs several ASCII escape characters.
"""

from __future__ import annotations

from typing import Iterator, Optional

from sisyphus import limits, syntax
from sisyphus.charset import CharSet
from sisyphus.errors import TooLarge
from sisyphus.parser import parse
from sisyphus.program import CHAR, LOOP_CHECK, Instruction, build_program


def _characters(charset: CharSet) -> str:
    # Listing a Unicode class at every occurrence could dwarf the program.
    intervals = charset.intervals
    if not intervals:
        return "empty set"
    if len(intervals) > 4:
        return f"{len(intervals)} intervals"
    parts = []
    for first, last in intervals:
        text = ascii(chr(first))
        if last != first:
            text += ".." + ascii(chr(last))
        parts.append(text)
    return ", ".join(parts)


def _repeat(minimum: int, maximum: Optional[int], greedy: bool) -> str:
    end = "unbounded" if maximum is None else str(maximum)
    return f"{minimum}..{end} " + ("greedy" if greedy else "lazy")


def _tree(root: syntax.Node) -> Iterator[str]:
    # Each literal, assertion, group or repeat consumes at least one character.
    # A separator can also introduce an empty branch. The remaining sequence
    # and choice nodes have at least two children each.
    bound = 4 * limits.MAX_PATTERN_LENGTH + 1
    pending = [(root, 0)]
    visited = 0
    while pending:
        node, depth = pending.pop()
        visited += 1
        if visited > bound:
            raise TooLarge("syntax tree nodes", visited, bound)
        if isinstance(node, syntax.Char):
            label = "Char " + _characters(node.charset)
        elif isinstance(node, syntax.Assert):
            label = "Assert " + node.kind
        elif isinstance(node, syntax.Group):
            label = "Group" if node.index is None else f"Capture {node.index}"
            if node.name is not None:
                label += " " + ascii(node.name)
            pending.append((node.body, depth + 1))
        elif isinstance(node, syntax.Repeat):
            label = "Repeat " + _repeat(node.min, node.max, node.greedy)
            pending.append((node.body, depth + 1))
        elif isinstance(node, (syntax.Cat, syntax.Alt)):
            if isinstance(node, syntax.Cat):
                label, children = "Sequence", node.items
            else:
                label, children = "Choice", node.options
            pending.extend((child, depth + 1) for child in reversed(children))
        else:
            label = "Empty"
        yield f"{'  ' * depth}[{node.start},{node.end}) {label}"


def _instruction(row: Instruction) -> str:
    if row[0] == CHAR:
        return "CHAR " + _characters(row[1])
    if row[0] == LOOP_CHECK:
        _, loop, minimum, maximum, greedy, body, exit_address = row
        bounds = _repeat(minimum, maximum, greedy)
        return f"LOOP_CHECK {loop} {bounds} body={body} exit={exit_address}"
    return " ".join(map(str, row))


def explain(pattern: str) -> str:
    """Compile before emitting anything so a rejection has no partial listing."""
    parsed = parse(pattern)
    code = build_program(parsed).instructions  # bounded by MAX_PROGRAM_SIZE
    lines = []
    if parsed.flags:
        lines.append("Flags  " + parsed.flags)
    lines.append("Syntax tree  [start, end) in characters")
    lines.extend(_tree(parsed.tree))
    count = len(code)
    lines.extend(("", f"Program  {count} instruction" + ("" if count == 1 else "s")))
    width = len(str(count - 1))
    for address, instruction in enumerate(code):
        lines.append(f"{address:{width}}  {_instruction(instruction)}")
    return "\n".join(lines)
