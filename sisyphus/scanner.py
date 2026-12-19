"""Tokens, escapes and character classes: the lexical half of the parser.

Invariant: this module reads the pattern in exactly the units CPython's ``re`` reads it
in, so that every syntax error surfaces at the same moment, with the same message and
the same position, as it does in ``re.compile``.

Why that needs care: CPython reads one *token* ahead, where a token is one character or
a backslash with the character after it. Some errors therefore fire one token early. A
pattern ending in a lone backslash is reported as soon as the token before it is
consumed, before anything that token would otherwise have caused. Reading the pattern
any other way gives different answers on inputs like ``[z-a\\``. The ``Scanner`` below
is written to that rule, and the parser tests pin it against ``re``.

Messages are worded as CPython words them, so that searching for one finds Python's
documentation.
"""

from __future__ import annotations

import unicodedata
from typing import List, Optional, Tuple, Union

from sisyphus.charset import CharSet, class_escape_set
from sisyphus.errors import RegexSyntaxError

DIGITS = frozenset("0123456789")
OCTAL_DIGITS = frozenset("01234567")
HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
ASCII_LETTERS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")

# Escapes that mean one fixed character, wherever they appear. \b is absent on purpose:
# outside a class it is a word boundary, inside a class it is backspace.
CONTROL_ESCAPES = {
    "\\a": 0x07,
    "\\f": 0x0C,
    "\\n": 0x0A,
    "\\r": 0x0D,
    "\\t": 0x09,
    "\\v": 0x0B,
    "\\\\": 0x5C,
}

BACKSPACE = 0x08


class Scanner:
    """The pattern as a stream of tokens with one token of lookahead.

    ``next`` is the token about to be read, or ``None`` at the end. ``tell()`` is the
    offset where ``next`` starts, which is also the offset just past the token most
    recently read.
    """

    def __init__(self, text: str) -> None:
        self.text = text
        self._index = 0
        self.next: Optional[str] = None
        self._advance()

    def _advance(self) -> None:
        index = self._index
        if index >= len(self.text):
            self.next = None
            return
        token = self.text[index]
        if token == "\\":
            if index + 1 >= len(self.text):
                raise RegexSyntaxError("bad escape (end of pattern)", len(self.text) - 1)
            token = self.text[index : index + 2]
        self._index = index + len(token)
        self.next = token

    def get(self) -> Optional[str]:
        token = self.next
        self._advance()
        return token

    def match(self, token: str) -> bool:
        if self.next == token:
            self._advance()
            return True
        return False

    def tell(self) -> int:
        return self._index - len(self.next or "")

    def seek(self, offset: int) -> None:
        self._index = offset
        self._advance()

    def get_while(self, count: int, allowed: frozenset) -> str:
        """Read up to ``count`` single-character tokens drawn from ``allowed``."""
        result = ""
        for _ in range(count):
            if self.next not in allowed:
                break
            result += self.next
            self._advance()
        return result

    def get_until(self, terminator: str, what: str) -> str:
        """Read tokens up to ``terminator``, which is consumed. Used for group names
        and \\N{...}. The text must not be empty."""
        result = ""
        while True:
            token = self.get()
            if token is None:
                if not result:
                    raise self.error("missing " + what)
                raise self.error("missing %s, unterminated name" % terminator, len(result))
            if token == terminator:
                if not result:
                    raise self.error("missing " + what, 1)
                return result
            result += token

    def error(self, message: str, back: int = 0) -> RegexSyntaxError:
        """An error positioned ``back`` characters before the current offset."""
        return RegexSyntaxError(message, self.tell() - back)


# CPython's parse-time item for one character position, as the tuple shape of the
# (op, av) pair its parser builds. The parser compares these to decide which
# alternatives CPython rewrites, so two keys are equal exactly when CPython's items
# are. The shapes are ("LITERAL", code point), ("NOT_LITERAL", code point), ("ANY",)
# and ("IN", members), where members are, in source order after CPython's _uniq,
# ("NEGATE",) first if negated, then ("LITERAL", c), ("RANGE", lo, hi) and
# ("CATEGORY", letter) with letter one of dDsSwW. Flags never enter a key, because
# CPython applies them when compiling, not when parsing.
ItemKey = Tuple

# What an escape outside a class turned out to be.
CharResult = Tuple[str, CharSet, ItemKey]  # ("char", set, key)
AnchorResult = Tuple[str, str]  # ("anchor", "\\A" and friends)
BackrefResult = Tuple[str, int]  # ("backref", group number)
EscapeResult = Union[CharResult, AnchorResult, BackrefResult]


def _code_point_escape(scanner: Scanner, token: str) -> Optional[int]:
    """\\x, \\u, \\U and \\N{...}, which mean the same inside and outside a class.
    Returns None when ``token`` is none of them."""
    letter = token[1]
    if letter == "x":
        escape = token + scanner.get_while(2, HEX_DIGITS)
        if len(escape) != 4:
            raise scanner.error("incomplete escape %s" % escape, len(escape))
        return int(escape[2:], 16)
    if letter == "u":
        escape = token + scanner.get_while(4, HEX_DIGITS)
        if len(escape) != 6:
            raise scanner.error("incomplete escape %s" % escape, len(escape))
        return int(escape[2:], 16)
    if letter == "U":
        escape = token + scanner.get_while(8, HEX_DIGITS)
        if len(escape) != 10:
            raise scanner.error("incomplete escape %s" % escape, len(escape))
        value = int(escape[2:], 16)
        if value > 0x10FFFF:
            raise scanner.error("bad escape %s" % escape, len(escape))
        return value
    if letter == "N":
        if not scanner.match("{"):
            raise scanner.error("missing {")
        name = scanner.get_until("}", "character name")
        try:
            # lookup() also knows named sequences, which are several characters long;
            # CPython rejects those through the same message, via ord() failing.
            return ord(unicodedata.lookup(name))
        except (KeyError, TypeError):
            raise scanner.error(
                "undefined character name %r" % name, len(name) + len("\\N{}")
            ) from None
        except ValueError:
            # A lone surrogate in the name cannot be encoded for the lookup. CPython
            # reports that as a bad \N escape, positioned back from the closing }.
            raise scanner.error("bad escape %s" % token, len(token)) from None
    return None


def read_escape(scanner: Scanner, token: str, ascii_only: bool) -> EscapeResult:
    """Decode an escape outside a class. ``token`` has just been read."""
    if token in ("\\A", "\\Z", "\\z", "\\b", "\\B"):
        return ("anchor", token)
    category = class_escape_set(token[1], ascii_only)
    if category is not None:
        return ("char", category, ("IN", (("CATEGORY", token[1]),)))
    if token in CONTROL_ESCAPES:
        return _literal(CONTROL_ESCAPES[token])
    code_point = _code_point_escape(scanner, token)
    if code_point is not None:
        return _literal(code_point)
    letter = token[1]
    if letter == "0":
        return _literal(int(scanner.get_while(2, OCTAL_DIGITS) or "0", 8))
    if letter in DIGITS:
        # Python's rule: three octal digits make an octal escape, anything shorter is
        # a group number. So \12 is group 12, and \123 is chr(0o123).
        escape = token
        if scanner.next in DIGITS:
            escape += scanner.get()
            if (
                escape[1] in OCTAL_DIGITS
                and escape[2] in OCTAL_DIGITS
                and scanner.next in OCTAL_DIGITS
            ):
                escape += scanner.get()
                value = int(escape[1:], 8)
                if value > 0o377:
                    raise scanner.error(
                        "octal escape value %s outside of range 0-0o377" % escape,
                        len(escape),
                    )
                return _literal(value)
        return ("backref", int(escape[1:]))
    if letter in ASCII_LETTERS:
        raise scanner.error("bad escape %s" % token, len(token))
    return _literal(ord(letter))


def _literal(code_point: int) -> CharResult:
    return ("char", CharSet.single(code_point), ("LITERAL", code_point))


# One member of a class before it is folded into a set: a code point, or a whole set
# from \d and friends. Ranges need to know which, because \d-x is an error. Once a
# range is formed, its first member is taken back out and the range kept separately.
ClassMember = Tuple[str, Union[int, CharSet]]


def _read_class_escape(scanner: Scanner, token: str, ascii_only: bool) -> ClassMember:
    if token == "\\b":
        return ("point", BACKSPACE)
    if token in CONTROL_ESCAPES:
        return ("point", CONTROL_ESCAPES[token])
    category = class_escape_set(token[1], ascii_only)
    if category is not None:
        return ("set", category)
    code_point = _code_point_escape(scanner, token)
    if code_point is not None:
        return ("point", code_point)
    letter = token[1]
    if letter in OCTAL_DIGITS:
        # Inside a class there are no backreferences, so any digit 0-7 starts an
        # octal escape of up to three digits.
        escape = token + scanner.get_while(2, OCTAL_DIGITS)
        value = int(escape[1:], 8)
        if value > 0o377:
            raise scanner.error(
                "octal escape value %s outside of range 0-0o377" % escape, len(escape)
            )
        return ("point", value)
    if letter in DIGITS or letter in ASCII_LETTERS:
        raise scanner.error("bad escape %s" % token, len(token))
    return ("point", ord(letter))


def _member_key(member: ClassMember, token: str) -> ItemKey:
    if member[0] == "point":
        return ("LITERAL", member[1])
    return ("CATEGORY", token[1])


def read_class(scanner: Scanner, ascii_only: bool) -> Tuple[CharSet, ItemKey]:
    """Read a class whose ``[`` has just been read, through its closing ``]``.
    Returns the set it matches and CPython's item key for it (see ``ItemKey``)."""
    open_at = scanner.tell() - 1
    negate = scanner.match("^")
    members: List[ClassMember] = []
    ranges: List[Tuple[int, int]] = []
    sets: List[CharSet] = []
    # CPython's member list, in the order its parser appends to it.
    key_members: List[ItemKey] = []

    def unterminated() -> RegexSyntaxError:
        return RegexSyntaxError("unterminated character set", open_at)

    while True:
        token = scanner.get()
        if token is None:
            raise unterminated()
        # A ] that comes first, before any member, is a literal.
        if token == "]" and (members or ranges):
            break
        if token[0] == "\\":
            first = _read_class_escape(scanner, token, ascii_only)
        else:
            first = ("point", ord(token))
        members.append(first)
        if not scanner.match("-"):
            key_members.append(_member_key(first, token))
            continue
        other = scanner.get()
        if other is None:
            raise unterminated()
        if other == "]":
            # [a-] : the hyphen is literal and the class ends here.
            members.append(("point", ord("-")))
            key_members.append(_member_key(first, token))
            key_members.append(("LITERAL", ord("-")))
            break
        if other[0] == "\\":
            second = _read_class_escape(scanner, other, ascii_only)
        else:
            second = ("point", ord(other))
        bad_range = "bad character range %s-%s" % (token, other)
        # CPython reports the range by its two tokens, so \x41-\x40 reads as \x-\x.
        span = len(token) + 1 + len(other)
        if first[0] != "point" or second[0] != "point":
            raise scanner.error(bad_range, span)
        if second[1] < first[1]:
            raise scanner.error(bad_range, span)
        members.pop()
        ranges.append((first[1], second[1]))  # type: ignore[arg-type]
        key_members.append(("RANGE", first[1], second[1]))

    for kind, value in members:
        if kind == "point":
            ranges.append((value, value))  # type: ignore[arg-type]
        elif kind == "set":
            sets.append(value)  # type: ignore[arg-type]
    result = CharSet.from_intervals(ranges)
    # There are at most six distinct escape sets, but a hostile class may repeat them
    # thousands of times, and each union walks hundreds of Unicode intervals.
    for extra in dict.fromkeys(sets):
        result = result.union(extra)
    return (result.negate() if negate else result), _class_key(key_members, negate)


def _class_key(key_members: List[ItemKey], negate: bool) -> ItemKey:
    """CPython's item for a class: duplicates dropped keeping the first, and a class
    of one plain character is that character (or NOT_LITERAL when negated). A range,
    even [a-a], or a category keeps it a set."""
    unique = tuple(dict.fromkeys(key_members))
    if len(unique) == 1 and unique[0][0] == "LITERAL":
        return ("NOT_LITERAL", unique[0][1]) if negate else unique[0]
    if negate:
        return ("IN", (("NEGATE",),) + unique)
    return ("IN", unique)
