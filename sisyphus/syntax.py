"""Syntax tree for a parsed pattern.

Invariant: a tree says what the pattern matches and nothing about how the text was
written. Flags are already applied (``.`` under DOTALL is the full set, ``^`` under
MULTILINE is ``LINE_START``), comments and flag groups are gone, and every character
or character class is a ``Char`` holding a ``CharSet``. Two patterns that differ only
in spelling, such as ``a{0,}`` and ``a*``, give equal trees.

Shape rules, so that equal meaning gives equal trees:

- A sequence of zero items is ``Empty``, of one item is that item, of more is ``Cat``.
- An alternation of one option is that option, of more is ``Alt``.
- ``(?:...)`` is kept as a ``Group`` with ``index`` ``None``, because its span is
  useful when explaining a verdict.

``start`` and ``end`` are character offsets into the pattern text. They are excluded
from equality, so a tree printed and parsed again compares equal to the original.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Tuple, Union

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

ASSERT_KINDS = (
    BOS,
    EOS,
    DOLLAR,
    LINE_START,
    LINE_END,
    WORD_BOUNDARY,
    NOT_WORD_BOUNDARY,
)


@dataclass(frozen=True)
class Empty:
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Char:
    charset: CharSet
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Cat:
    items: Tuple["Node", ...]
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Alt:
    options: Tuple["Node", ...]  # in priority order: the first is tried first
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Repeat:
    body: "Node"
    min: int
    max: Optional[int]  # None means unbounded
    greedy: bool
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Group:
    body: "Node"
    index: Optional[int]  # None for a non-capturing group
    name: Optional[str]
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


@dataclass(frozen=True)
class Assert:
    kind: str  # one of ASSERT_KINDS
    start: int = field(default=0, compare=False)
    end: int = field(default=0, compare=False)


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
