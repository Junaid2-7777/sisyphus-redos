"""Syntax tree for a parsed pattern.

Invariant: a tree says what the pattern matches and nothing about how the text was
written. Flags are already applied (``.`` under DOTALL is the full set, ``^`` under
MULTILINE is ``LINE_START``), comments and flag groups are gone, and every character
or character class is a ``Char`` holding a ``CharSet``. Quantifier spellings with
the same bounds, such as ``a{0,}`` and ``a*``, give equal trees. Alternations are
rewritten as CPython's parser rewrites them (docs/03-regex-dialect.md section 2.3.1):
``a|b`` is one ``Char``, ``ab|ac`` is ``a`` then an alternation of ``b`` and ``c``
merged into one ``Char``. Nothing else is simplified: ``a{1}`` and ``a`` are different
trees.

Shape rules, so that the same structure always gives the same tree:

- A sequence of zero items is ``Empty``, of one item is that item, of more is ``Cat``.
- An alternation of one option is that option, of more is ``Alt``.
- ``(?:...)`` is kept as a ``Group`` with ``index`` ``None``, because its span is
  useful when explaining a verdict.

``start`` and ``end`` are character offsets into the pattern text. They are excluded
from equality, so a tree printed and parsed again compares equal to the original.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Union

from sisyphus.charset import CharSet

# Assertion kinds. BOS and EOS are \A and \Z. DOLLAR is $ without MULTILINE: end of
# string, or just before a newline that is the last character.
BOS = "BOS"
EOS = "EOS"
DOLLAR = "DOLLAR"
LINE_START = "LINE_START"
LINE_END = "LINE_END"
WORD_BOUNDARY = "WORD_BOUNDARY"
NOT_WORD_BOUNDARY = "NOT_WORD_BOUNDARY"


class _Node:
    """Shared behaviour of all tree nodes.

    Equality, hashing and repr walk the tree with an explicit stack instead of the
    recursive methods ``dataclass`` would generate, because a tree at the nesting limit
    is several hundred nodes deep and must not exhaust the interpreter stack on 3.9.
    Each subclass lists in ``_fields`` the fields that carry meaning; ``start`` and
    ``end`` are left out, so position never affects equality.
    """

    _fields: Tuple[str, ...] = ()

    def _children(self) -> List["_Node"]:
        children: List[_Node] = []
        for name in self._fields:
            value = getattr(self, name)
            if isinstance(value, _Node):
                children.append(value)
            elif isinstance(value, tuple):
                children.extend(item for item in value if isinstance(item, _Node))
        return children

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, _Node):
            return NotImplemented
        pending = [(self, other)]
        while pending:
            left, right = pending.pop()
            if left is right:
                continue
            if type(left) is not type(right):
                return False
            for name in left._fields:
                left_value, right_value = getattr(left, name), getattr(right, name)
                if isinstance(left_value, _Node):
                    pending.append((left_value, right_value))
                elif isinstance(left_value, tuple):
                    if len(left_value) != len(right_value):
                        return False
                    pending.extend(zip(left_value, right_value))
                elif left_value != right_value:
                    return False
        return True

    def __ne__(self, other: object) -> bool:
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    def __hash__(self) -> int:
        # Post-order, so each node's hash is built from its children's cached hashes.
        pending: List[Tuple[_Node, bool]] = [(self, False)]
        while pending:
            node, children_done = pending.pop()
            if "_hash" in node.__dict__:
                continue
            if not children_done:
                pending.append((node, True))
                pending.extend((child, False) for child in node._children())
                continue
            parts: List[object] = [type(node).__name__]
            for name in node._fields:
                value = getattr(node, name)
                if isinstance(value, _Node):
                    parts.append(value.__dict__["_hash"])
                elif isinstance(value, tuple):
                    parts.append(tuple(item.__dict__["_hash"] for item in value))
                else:
                    parts.append(value)
            object.__setattr__(node, "_hash", hash(tuple(parts)))
        return self.__dict__["_hash"]

    def __repr__(self) -> str:
        pieces: List[str] = []
        # Each entry is either text to emit or a node still to be written out.
        pending: List[Union[str, _Node]] = [self]
        while pending:
            entry = pending.pop()
            if isinstance(entry, str):
                pieces.append(entry)
                continue
            parts: List[Union[str, _Node]] = [type(entry).__name__ + "("]
            for position, name in enumerate(entry._fields):
                parts.append(("" if position == 0 else ", ") + name + "=")
                value = getattr(entry, name)
                if isinstance(value, _Node):
                    parts.append(value)
                elif isinstance(value, tuple):
                    parts.append("(")
                    for index, item in enumerate(value):
                        if index:
                            parts.append(", ")
                        parts.append(item)
                    parts.append(",)" if len(value) == 1 else ")")
                else:
                    parts.append(repr(value))
            parts.append(")")
            pending.extend(reversed(parts))
        return "".join(pieces)

    # Nodes are immutable, so a copy can be the node itself; this also keeps copy and
    # deepcopy from recursing down a deep tree.
    def __copy__(self) -> "_Node":
        return self

    def __deepcopy__(self, memo: Dict[int, object]) -> "_Node":
        return self


@dataclass(frozen=True, eq=False, repr=False)
class Empty(_Node):
    start: int = 0
    end: int = 0


@dataclass(frozen=True, eq=False, repr=False)
class Char(_Node):
    _fields = ("charset",)
    charset: CharSet
    start: int = 0
    end: int = 0


@dataclass(frozen=True, eq=False, repr=False)
class Cat(_Node):
    _fields = ("items",)
    items: Tuple["Node", ...]
    start: int = 0
    end: int = 0


@dataclass(frozen=True, eq=False, repr=False)
class Alt(_Node):
    _fields = ("options",)
    options: Tuple["Node", ...]  # in priority order: the first is tried first
    start: int = 0
    end: int = 0


@dataclass(frozen=True, eq=False, repr=False)
class Repeat(_Node):
    _fields = ("body", "min", "max", "greedy")
    body: "Node"
    min: int
    max: Optional[int]  # None means unbounded
    greedy: bool
    start: int = 0
    end: int = 0


@dataclass(frozen=True, eq=False, repr=False)
class Group(_Node):
    _fields = ("body", "index", "name")
    body: "Node"
    index: Optional[int]  # None for a non-capturing group
    name: Optional[str]
    start: int = 0
    end: int = 0


@dataclass(frozen=True, eq=False, repr=False)
class Assert(_Node):
    _fields = ("kind",)
    kind: str  # one of the assertion kinds above
    start: int = 0
    end: int = 0


Node = Union[Empty, Char, Cat, Alt, Repeat, Group, Assert]


@dataclass(frozen=True)
class ParsedPattern:
    """A tree plus the facts about the whole pattern that the tree does not carry.

    ``flags`` holds the effective global flags as sorted letters drawn from ``amsx``.
    ``u`` is accepted on input and dropped, because it is the default for ``str``
    patterns. Only ``a`` still matters after parsing: it decides what ``\\b`` treats
    as a word character.
    """

    tree: Node
    flags: str
    group_count: int
    group_names: Tuple[Tuple[str, int], ...]  # (name, index) in index order
