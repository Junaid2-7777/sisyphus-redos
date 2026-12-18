"""Shared helpers for the parser tests: the ``re`` oracle, the table of known CPython
version differences, and the generators the differential and fuzz tests draw from.

Invariant: nothing here imports the code under test beyond the tree and character set
types, so every expected value produced here comes from CPython's ``re`` or from the
generator's own construction, never from ``sisyphus.parser``.

Everything random is driven by a ``random.Random`` seeded from ``FUZZ_SEED``, so a run
is repeatable. ``SISYPHUS_FUZZ`` raises (or lowers) the iteration counts and
``SISYPHUS_FUZZ_SEED`` changes the seed; both are read once, here.
"""

from __future__ import annotations

import bisect
import os
import random
import re
import string
import sys
import unicodedata
import warnings
from dataclasses import dataclass
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

from sisyphus.charset import MAX_CODE_POINT, CharSet, digit_class, space_class, word_class
from sisyphus.syntax import (
    BOS,
    DOLLAR,
    EOS,
    LINE_END,
    LINE_START,
    NOT_WORD_BOUNDARY,
    WORD_BOUNDARY,
    Alt,
    Assert,
    Cat,
    Char,
    Empty,
    Group,
    Node,
    Repeat,
)

FUZZ_SEED = int(os.environ.get("SISYPHUS_FUZZ_SEED", "20261219"))


def fuzz_count(default: int) -> int:
    """Iterations for one fuzz family: ``default``, or ``SISYPHUS_FUZZ`` when set."""
    configured = os.environ.get("SISYPHUS_FUZZ")
    if configured is None or not configured.strip():
        return default
    return max(0, int(configured))


# ---------------------------------------------------------------------------------
# (a) The oracle.

RE_FLAGS = {
    "a": re.ASCII,
    "m": re.MULTILINE,
    "s": re.DOTALL,
    "x": re.VERBOSE,
    "u": re.UNICODE,
}


class ReOutcome(NamedTuple):
    """What ``re.compile`` did. ``status`` is ``ok``, ``error`` (``re.error``, with its
    ``msg`` and ``pos``), ``overflow`` (``OverflowError``, raised for repeat counts at
    or above ``MAXREPEAT``) or ``value_error`` (``ValueError``, raised for ASCII and
    UNICODE together). The last two carry no position."""

    status: str
    message: Optional[str]
    position: Optional[int]


RE_OK = ReOutcome("ok", None, None)

# Python 3.9 and 3.10 warn about a misplaced global flag group with this text and
# accept the pattern; 3.11 raises at the same position instead.
_MISPLACED_FLAGS_WARNING = re.compile(
    r"Flags not at the start of the expression .* but at position (\d+)\Z", re.DOTALL
)


def re_flag_bits(flags: str) -> int:
    bits = 0
    for letter in flags:
        bits |= RE_FLAGS[letter]
    return bits


def observe_re(pattern: str, flags: str = "") -> Tuple[ReOutcome, Optional[int]]:
    """Compile with CPython's ``re`` and return its outcome, plus the position of a
    misplaced global flag group if this interpreter only warned about one.

    Warnings are recorded and never shown: ``FutureWarning`` (possible set operations
    in a class) and ``DeprecationWarning`` are noise for a syntax oracle. Before 3.11
    ``re`` caches successful compiles and a cache hit does not warn again, so the cache
    is cleared first on those versions.
    """
    if sys.version_info < (3, 11):
        re.purge()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            re.compile(pattern, re_flag_bits(flags))
            outcome = RE_OK
        except re.error as err:
            outcome = ReOutcome("error", err.msg, err.pos)
        except OverflowError as err:
            outcome = ReOutcome("overflow", str(err), None)
        except ValueError as err:
            outcome = ReOutcome("value_error", str(err), None)
    misplaced_flags_at = None
    for record in caught:
        if issubclass(record.category, DeprecationWarning):
            found = _MISPLACED_FLAGS_WARNING.match(str(record.message))
            if found is not None:
                misplaced_flags_at = int(found.group(1))
                break
    return outcome, misplaced_flags_at


def re_outcome(pattern: str, flags: str = "") -> ReOutcome:
    """``("ok", None, None)``, ``("error", msg, pos)``, ``("overflow", msg, None)`` or
    ``("value_error", msg, None)`` for ``re.compile(pattern, flags)``."""
    return observe_re(pattern, flags)[0]


# ---------------------------------------------------------------------------------
# (b) Known version differences.


@dataclass(frozen=True)
class VersionDifference:
    """One construct where CPython's ``re`` changed between 3.9 and 3.14.

    Sisyphus behaves the same on every version (``sisyphus`` says how). On the
    versions in ``old_versions`` the running ``re`` cannot serve as the oracle for a
    pattern that ``applies`` to, and ``check`` says what is checked instead:

    - ``"r1"``: only rule R1. If Sisyphus accepts, ``re`` must accept too. Exact
      agreement is left to the CI cells running newer interpreters.
    - ``"misplaced_flags"``: the old ``re`` warns and carries on where 3.11 raises, so
      the 3.11 error is rebuilt exactly from the warning's position.

    ``verified`` lists the interpreters on which the row's ``example`` was run and
    behaved as described; ``unverified`` lists versions in the range that nobody has
    run yet. ``test_version_table_matches_this_interpreter`` re-checks the example on
    whatever interpreter runs the suite, so a wrong row fails on the CI cell for that
    version.
    """

    construct: str
    old_versions: Tuple[Tuple[int, int], Tuple[int, int]]  # [first, after_last)
    old_re: str
    new_re: str
    sisyphus: str
    example: str
    example_old: ReOutcome
    example_new: ReOutcome
    check: str
    verified: Tuple[str, ...]
    unverified: Tuple[str, ...]
    applies: Callable[[str, ReOutcome, Optional[int]], bool]
    # What the example does where int() has no digit limit, if that changes it. The
    # limit is a security fix added in patch releases, so a minor version alone does
    # not say whether it is there: 3.9.13 (macOS and Windows CI) has none.
    example_without_int_limit: Optional[ReOutcome] = None

    def expected_example(self) -> ReOutcome:
        if self.example_without_int_limit is not None and not INT_HAS_DIGIT_LIMIT:
            return self.example_without_int_limit
        if self.covers_running_version():
            return self.example_old
        return self.example_new

    def covers_running_version(self) -> bool:
        first, after_last = self.old_versions
        return first <= sys.version_info[:2] < after_last


def _looks_possessive_or_atomic(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    # Before 3.11, "a*+" fails at the "+" with "multiple repeat", and "(?>" fails
    # with "unknown extension ?>". "a**" also says "multiple repeat", but at a "*",
    # and 3.11+ says the same about it, so it is not caught here.
    if outcome.status != "error":
        return False
    if outcome.message == "unknown extension ?>":
        return True
    return (
        outcome.message == "multiple repeat"
        and outcome.position is not None
        and pattern[outcome.position : outcome.position + 1] == "+"
    )


def _has_misplaced_flags_warning(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    return misplaced_flags_at is not None


def _looks_like_z_escape(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    # Inside a class \z is a bad escape on every version; outside it is accepted from
    # 3.14. Telling the two apart needs a parser, so both are relaxed to R1 here and
    # the class case is checked exactly on 3.14.
    return (
        outcome.status == "error"
        and outcome.message == "bad escape \\z"
        and outcome.position is not None
        and pattern[outcome.position : outcome.position + 2] == "\\z"
    )


_TEMPLATE_FLAG = re.compile(r"\(\?-?[a-zA-Z]*t")


def _mentions_template_flag(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    # Any flag group whose letters include "t". Cheap and a little too wide (it also
    # matches inside a class); too wide only means R1 instead of exact on old versions.
    return _TEMPLATE_FLAG.search(pattern) is not None


_HUGE_U_ESCAPE = re.compile(r"\\U[89a-fA-F][0-9a-fA-F]{7}")


def _looks_like_huge_u_escape(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    # chr() of a value that does not fit a C int raises OverflowError before 3.14,
    # with no position. Only \U can spell such a value.
    return (
        outcome.status == "overflow"
        and outcome.message == "Python int too large to convert to C int"
        and _HUGE_U_ESCAPE.search(pattern) is not None
    )


_CONDITIONAL_REFERENCE = re.compile(r"\(\?\(([^)]*)\)")


def _is_loose_group_number(text: str) -> bool:
    if text.isascii() and text.isdigit():
        return False
    try:
        int(text)
    except ValueError:
        return False
    return True


def _looks_like_loose_conditional_number(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    # Before 3.12 the reference in "(?(...)" went through int(), which also takes
    # signs, spaces, underscores and non-ASCII digits. 3.12 requires ASCII digits.
    return any(
        _is_loose_group_number(found.group(1))
        for found in _CONDITIONAL_REFERENCE.finditer(pattern)
    )


_COUNTED_REPEAT = re.compile(r"\{\d*,?\d*\}")


def _looks_like_huge_lookbehind(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    # Before 3.11 a lookbehind too wide for the engine was reported as not fixed
    # width. Both versions reject it, so only the message is relaxed, and only for a
    # lookbehind pattern with a counted repeat somewhere, which is how a huge width
    # is spelled. Variable-width lookbehinds with counted repeats are relaxed too.
    return (
        outcome.status == "error"
        and outcome.message == "look-behind requires fixed-width pattern"
        and "(?<" in pattern
        and _COUNTED_REPEAT.search(pattern) is not None
    )


_LONG_DIGIT_RUN = re.compile(r"[0-9]{4301}")


def _looks_like_long_conditional_number(
    pattern: str, outcome: ReOutcome, misplaced_flags_at: Optional[int]
) -> bool:
    # int() refuses more than 4,300 digits by default. Before 3.12 re catches that
    # ValueError for a "(?(...)" reference and reports a bad group name instead. A
    # long repeat count needs no row: re passes int()'s own error through on every
    # version, and Sisyphus reports the running int()'s message, so they agree.
    return any(
        _LONG_DIGIT_RUN.search(found.group(1)) is not None
        for found in _CONDITIONAL_REFERENCE.finditer(pattern)
    )


def _int_refuses(digits: str) -> bool:
    try:
        int(digits)
    except ValueError:
        return True
    return False


INT_HAS_DIGIT_LIMIT = _int_refuses("1" * 5000)

_LONG_CONDITIONAL_DIGITS = "1" * 5000
_LONG_CONDITIONAL = "()(?(%s)a)" % _LONG_CONDITIONAL_DIGITS

# Interpreters each row's example has been run on, behaving as the row says. The
# first three are local runs on 18 December 2026; the rest are the CI cells of
# GitHub Actions runs 50409344807 and 50410667908 on 19 December 2026, where macOS
# and Windows provide 3.9.13 and 3.10.11 and Linux 3.9.25 and 3.10.22. The
# long-conditional row was first run in CI in 50410667908, which passed everywhere.
_VERIFIED_LOCALLY = ("3.10.22", "3.12.15", "3.14.7")
_VERIFIED = _VERIFIED_LOCALLY + (
    "3.9.13", "3.9.25", "3.10.11", "3.11.9", "3.11.18", "3.12.10", "3.12.16",
    "3.13.17", "3.13.18", "3.14.10", "3.14.11",
)

_INT_LIMIT_MESSAGE = (
    "Exceeds the limit (4300%s) for integer string conversion: value has 5000 digits;"
    " use sys.set_int_max_str_digits() to increase the limit"
)

VERSION_TABLE: Tuple[VersionDifference, ...] = (
    # First, because before 3.11 "a(?t)" also warns about misplaced flags, and the
    # misplaced-flags row would then rebuild the wrong 3.13 error.
    VersionDifference(
        construct="TEMPLATE flag (?t)",
        old_versions=((3, 9), (3, 13)),
        old_re="accepted as the TEMPLATE flag",
        new_re="unknown extension ?t",
        sisyphus="syntax: unknown extension ?t",
        example="(?t)a",
        example_old=RE_OK,
        example_new=ReOutcome("error", "unknown extension ?t", 1),
        check="r1",
        verified=_VERIFIED,
        unverified=(),
        applies=_mentions_template_flag,
    ),
    VersionDifference(
        construct="possessive quantifiers and atomic groups",
        old_versions=((3, 9), (3, 11)),
        old_re="multiple repeat at the '+', or unknown extension ?>",
        new_re="accepted",
        sisyphus="unsupported: possessive quantifier, atomic group",
        example="a*+",
        example_old=ReOutcome("error", "multiple repeat", 2),
        example_new=RE_OK,
        check="r1",
        verified=_VERIFIED,
        unverified=(),
        applies=_looks_possessive_or_atomic,
    ),
    VersionDifference(
        construct="global flags not at the start, a(?s)b",
        old_versions=((3, 9), (3, 11)),
        old_re="DeprecationWarning, then accepted",
        new_re="global flags not at the start of the expression",
        sisyphus="syntax: global flags not at the start of the expression",
        example="a(?s)b",
        example_old=RE_OK,
        example_new=ReOutcome(
            "error", "global flags not at the start of the expression", 1
        ),
        check="misplaced_flags",
        verified=_VERIFIED,
        unverified=(),
        applies=_has_misplaced_flags_warning,
    ),
    VersionDifference(
        construct="\\z escape",
        old_versions=((3, 9), (3, 14)),
        old_re="bad escape \\z",
        new_re="accepted, same as \\Z",
        sisyphus="unsupported: \\z escape",
        example="a\\z",
        example_old=ReOutcome("error", "bad escape \\z", 1),
        example_new=RE_OK,
        check="r1",
        verified=_VERIFIED,
        unverified=(),
        applies=_looks_like_z_escape,
    ),
    VersionDifference(
        construct="\\U escape of 0x80000000 or more",
        old_versions=((3, 9), (3, 13)),
        old_re="OverflowError: Python int too large to convert to C int, no position",
        new_re="bad escape \\UXXXXXXXX, like any value above 0x10FFFF",
        sisyphus="syntax: bad escape \\UXXXXXXXX",
        example="\\U80000000",
        example_old=ReOutcome(
            "overflow", "Python int too large to convert to C int", None
        ),
        example_new=ReOutcome("error", "bad escape \\U80000000", 0),
        check="r1",
        verified=_VERIFIED,
        unverified=(),
        applies=_looks_like_huge_u_escape,
    ),
    VersionDifference(
        construct="conditional group number that is not plain ASCII digits",
        old_versions=((3, 9), (3, 12)),
        old_re="read with int(), so (?(+1)...) and (?( 1)...) refer to group 1",
        new_re="bad character in group name '+1'",
        sisyphus="syntax: bad character in group name '+1'",
        example="(a)(?(+1)b)",
        example_old=RE_OK,
        example_new=ReOutcome("error", "bad character in group name '+1'", 6),
        check="r1",
        verified=_VERIFIED,
        unverified=(),
        applies=_looks_like_loose_conditional_number,
    ),
    VersionDifference(
        construct="lookbehind wider than the engine allows",
        old_versions=((3, 9), (3, 11)),
        old_re="look-behind requires fixed-width pattern, no position",
        new_re="looks too much behind, no position",
        sisyphus="syntax: looks too much behind",
        example="(?<=(?:a{65536}){65536})",
        example_old=ReOutcome("error", "look-behind requires fixed-width pattern", None),
        example_new=ReOutcome("error", "looks too much behind", None),
        check="r1",
        verified=_VERIFIED,
        unverified=(),
        applies=_looks_like_huge_lookbehind,
    ),
    VersionDifference(
        construct="conditional group number longer than int()'s 4,300-digit limit",
        old_versions=((3, 9), (3, 12)),
        old_re="bad character in group name '<the digits>', at the first digit",
        new_re="int()'s ValueError, no position",
        sisyphus="syntax: the running int()'s ValueError message, no position",
        example=_LONG_CONDITIONAL,
        example_old=ReOutcome(
            "error", "bad character in group name '%s'" % _LONG_CONDITIONAL_DIGITS, 5
        ),
        example_new=ReOutcome("value_error", _INT_LIMIT_MESSAGE % " digits", None),
        check="r1",
        verified=_VERIFIED,
        unverified=(),
        applies=_looks_like_long_conditional_number,
        # The number is read, so it is a group that does not exist (re 3.10.22,
        # 3.12.15 and 3.14.7 with PYTHONINTMAXSTRDIGITS=0).
        example_without_int_limit=ReOutcome(
            "error", "invalid group reference %s" % _LONG_CONDITIONAL_DIGITS, 5
        ),
    ),
)


class Expectation(NamedTuple):
    """What the differential test holds Sisyphus to for one pattern.

    ``outcome`` is the ``re`` outcome to compare with, already corrected by the
    version table when a row rebuilt it. ``exact`` is False when a row reduced the
    check to R1. ``row`` names the row that applied, if any, for failure messages.
    """

    outcome: ReOutcome
    exact: bool
    row: Optional[str]


def expectation(pattern: str, flags: str = "") -> Expectation:
    outcome, misplaced_flags_at = observe_re(pattern, flags)
    for row in VERSION_TABLE:
        if not row.covers_running_version():
            continue
        if not row.applies(pattern, outcome, misplaced_flags_at):
            continue
        if row.check == "misplaced_flags":
            rebuilt = ReOutcome(
                "error",
                "global flags not at the start of the expression",
                misplaced_flags_at,
            )
            return Expectation(rebuilt, True, row.construct)
        return Expectation(outcome, False, row.construct)
    return Expectation(outcome, True, None)


# ---------------------------------------------------------------------------------
# (c) Random syntax trees.
#
# Trees are built in the canonical shape syntax.py describes, so that printing and
# parsing one gives an equal tree: no Cat directly inside Cat, no Alt directly inside
# Cat, a Repeat body is a Char or a Group, an Assert is never repeated directly, and
# capturing groups are numbered in the order their "(" appears. Counted repeats never
# use {1,1}: whether "a{1}" parses to the same tree as "a" is not specified.


@dataclass(frozen=True)
class GeneratedPattern:
    tree: Node
    flags: str  # sorted letters from "amsx"
    group_count: int
    group_names: Tuple[Tuple[str, int], ...]


# Small, overlapping alphabet so alternatives and loops compete for the same input.
_COMMON_LITERALS = "aab"
_RARE_LITERALS = (
    "xyzAZ09_-,:=!<>#&~ \t\n"
    ".^$*+?{}[]()|\\"
    "\x00\x07\x0b\x7f\x85\xa0\xe9\u0130\u2028\u212a\uffff"
    "\ud800\udfff\U0001f600\U0010ffff"
)
_FLAG_CHOICES = ("", "", "", "", "m", "s", "x", "a", "ms", "sx", "amsx")


def dot_charset(flags: str) -> CharSet:
    if "s" in flags:
        return CharSet.ANY
    return CharSet.ANY.subtract(CharSet.single(ord("\n")))


_SHORTHAND_CACHE: Dict[bool, Tuple[Tuple[str, CharSet], ...]] = {}


def shorthand_classes(flags: str) -> Tuple[Tuple[str, CharSet], ...]:
    """The class escapes and their sets under ``flags``, in printing preference."""
    ascii_only = "a" in flags
    cached = _SHORTHAND_CACHE.get(ascii_only)
    if cached is None:
        digit = digit_class(ascii_only)
        space = space_class(ascii_only)
        word = word_class(ascii_only)
        cached = (
            ("\\d", digit),
            ("\\s", space),
            ("\\w", word),
            ("\\D", digit.negate()),
            ("\\S", space.negate()),
            ("\\W", word.negate()),
        )
        _SHORTHAND_CACHE[ascii_only] = cached
    return cached


class TreeGenerator:
    """Draws canonical trees. Weights favour nested loops and overlapping options."""

    def __init__(self, rng: random.Random, flags: str, max_depth: int = 4) -> None:
        self.rng = rng
        self.flags = "".join(sorted(set(flags)))
        self.max_depth = max_depth
        self.group_count = 0
        self.group_names: List[Tuple[str, int]] = []

    def generate(self) -> GeneratedPattern:
        tree = self.regex(self.max_depth)
        return GeneratedPattern(
            tree, self.flags, self.group_count, tuple(self.group_names)
        )

    def regex(self, depth: int) -> Node:
        rng = self.rng
        if depth > 0 and rng.random() < 0.3:
            options = tuple(self.sequence(depth) for _ in range(rng.choice((2, 2, 3))))
            return Alt(options)
        return self.sequence(depth)

    def sequence(self, depth: int) -> Node:
        count = self.rng.choice((0, 1, 1, 2, 2, 3, 4))
        items = tuple(self.item(depth) for _ in range(count))
        if not items:
            return Empty()
        if len(items) == 1:
            return items[0]
        return Cat(items)

    def item(self, depth: int) -> Node:
        roll = self.rng.random()
        if roll < 0.35:
            return self.repeat(depth)
        if roll < 0.62 or (roll >= 0.72 and depth <= 0):
            return self.char()
        if roll < 0.72:
            return self.assertion()
        return self.group(depth)

    def atom(self, depth: int) -> Node:
        if depth > 0 and self.rng.random() < 0.45:
            return self.group(depth)
        return self.char()

    def group(self, depth: int) -> Node:
        rng = self.rng
        roll = rng.random()
        if roll < 0.5:
            return Group(self.regex(depth - 1), None, None)
        self.group_count += 1
        index = self.group_count
        name = None
        if roll > 0.8:
            name = rng.choice(("n", "_g", "word", "x1", "\xe9")) + str(index)
            self.group_names.append((name, index))
        return Group(self.regex(depth - 1), index, name)

    def repeat(self, depth: int) -> Node:
        rng = self.rng
        body = self.atom(depth)
        shape = rng.random()
        if shape < 0.3:
            low, high = 0, None
        elif shape < 0.5:
            low, high = 1, None
        elif shape < 0.6:
            low, high = 0, 1
        else:
            low = rng.choice((0, 0, 1, 2, 3, 5))
            high = rng.choice((None, low, low + 1, low + 3, low + 10))
            if rng.random() < 0.03:
                low = rng.choice((100, 65535, 1000000))
                high = rng.choice((None, low, low + 7))
            if (low, high) == (1, 1):
                high = 2
        return Repeat(body, low, high, rng.random() < 0.75)

    def assertion(self) -> Node:
        if "m" in self.flags:
            kinds = (BOS, EOS, LINE_START, LINE_END, WORD_BOUNDARY, NOT_WORD_BOUNDARY)
        else:
            kinds = (BOS, EOS, DOLLAR, DOLLAR, WORD_BOUNDARY, NOT_WORD_BOUNDARY)
        return Assert(self.rng.choice(kinds))

    def char(self) -> Node:
        return Char(self.charset())

    def charset(self) -> CharSet:
        rng = self.rng
        roll = rng.random()
        if roll < 0.55:
            return CharSet.single(ord(rng.choice(_COMMON_LITERALS)))
        if roll < 0.68:
            return CharSet.single(ord(rng.choice(_RARE_LITERALS)))
        if roll < 0.75:
            return dot_charset(self.flags)
        if roll < 0.82:
            return rng.choice(shorthand_classes(self.flags))[1]
        if roll < 0.98:
            return self.small_class()
        return rng.choice((CharSet.ANY, CharSet.EMPTY))

    def small_class(self) -> CharSet:
        rng = self.rng
        result = CharSet.EMPTY
        for _ in range(rng.choice((1, 2, 2, 3))):
            roll = rng.random()
            if roll < 0.5:
                part = CharSet.single(ord(rng.choice("ab-]^[\\" + _RARE_LITERALS)))
            elif roll < 0.85:
                low = rng.choice((ord("a"), ord("0"), 0, 0x7F, 0xD800, 0x10000))
                part = CharSet.range(low, low + rng.choice((0, 1, 2, 5, 25, 300)))
            else:
                part = rng.choice(shorthand_classes(self.flags))[1]
            result = result.union(part)
        if rng.random() < 0.25:
            result = result.negate()
        return result


def generate_patterns(seed: int, count: int) -> List[GeneratedPattern]:
    rng = random.Random(seed)
    return [
        TreeGenerator(rng, rng.choice(_FLAG_CHOICES), rng.choice((2, 3, 4))).generate()
        for _ in range(count)
    ]


# ---------------------------------------------------------------------------------
# (d) Printing a tree as pattern text.

_SPECIAL_OUTSIDE_CLASS = frozenset(".^$*+?{}[]\\|()")
_SPECIAL_INSIDE_CLASS = frozenset("\\]^-[")
_VERBOSE_WHITESPACE = frozenset(" \t\n\r\v\f")
_SHORT_ESCAPES = {
    "\a": "\\a",
    "\f": "\\f",
    "\n": "\\n",
    "\r": "\\r",
    "\t": "\\t",
    "\v": "\\v",
}
_STABLE_NAMED = frozenset(string.ascii_letters + string.digits)


def _is_subset(inner: CharSet, outer: CharSet) -> bool:
    """Whether every member of ``inner`` is in ``outer``, by binary search.

    ``inner.intersect(outer) == inner`` says the same but merges every interval of
    both, and the class escapes have hundreds; printing calls this for every class.
    Whichever side has fewer intervals is walked: ``inner``'s intervals must each lie
    inside one interval of ``outer``, or equally ``outer``'s gaps must miss ``inner``.
    """
    if not inner.intervals:
        return True
    if len(inner.intervals) <= len(outer.intervals) + 1:
        outer_lows = [low for low, _ in outer.intervals]
        for low, high in inner.intervals:
            slot = bisect.bisect_right(outer_lows, low) - 1
            if slot < 0 or outer.intervals[slot][1] < high:
                return False
        return True
    inner_lows = [low for low, _ in inner.intervals]
    for gap_low, gap_high in outer.negate().intervals:
        slot = bisect.bisect_right(inner_lows, gap_high) - 1
        if slot >= 0 and inner.intervals[slot][1] >= gap_low:
            return False
    return True


class Printer:
    """Turns a tree into pattern text with the same meaning under ``flags``.

    With no ``rng`` the spelling is canonical. With one, equivalent spellings are
    chosen at random: quantifier forms (``*``, ``{0,}``, ``{,}``), escapes (hex, octal,
    ``\\N{...}``, raw characters), negated classes, ``(?#...)`` comments and, under
    flag ``x``, whitespace and ``#`` comments. Each choice is one ``re`` treats as
    meaning the same thing, so the tree must not change.

    A Repeat body that is not a Char or a Group, and an Alt inside a Cat, are wrapped
    in ``(?:...)``. That keeps the meaning but adds a Group node, so a tree that needs
    it was not canonical and will not round-trip; the generator never makes one.
    """

    def __init__(self, flags: str, rng: Optional[random.Random] = None) -> None:
        self.flags = flags
        self.rng = rng
        self.verbose = "x" in flags
        self.dot = dot_charset(flags)
        self.shorthands = shorthand_classes(flags)

    def chance(self, probability: float) -> bool:
        return self.rng is not None and self.rng.random() < probability

    def pick(self, *options: str) -> str:
        if self.rng is None:
            return options[0]
        return self.rng.choice(options)

    def padding(self) -> str:
        """Text that ``re`` ignores between items: a comment group, or under ``x``
        whitespace and line comments."""
        if not self.chance(0.12):
            return ""
        if self.verbose and self.chance(0.7):
            return self.pick(" ", "\n", "\t ", " # note (x|\n", "#\n", "  ")
        return self.pick("(?#)", "(?#c)", "(?# a|b* )")

    def node(self, tree: Node) -> str:
        if isinstance(tree, Empty):
            return ""
        if isinstance(tree, Char):
            return self.charset(tree.charset)
        if isinstance(tree, Cat):
            parts = []
            for item in tree.items:
                text = self.node(item)
                if isinstance(item, (Alt, Cat)):
                    text = "(?:" + text + ")"
                parts.append(text)
            return "".join(part + self.padding() for part in parts)
        if isinstance(tree, Alt):
            return "|".join(
                self.padding() + self.node(option) + self.padding()
                for option in tree.options
            )
        if isinstance(tree, Group):
            if tree.index is None:
                opening = "(?:"
            elif tree.name is None:
                opening = "("
            else:
                opening = "(?P<" + tree.name + ">"
            return opening + self.padding() + self.node(tree.body) + ")"
        if isinstance(tree, Repeat):
            body = self.node(tree.body)
            if not isinstance(tree.body, (Char, Group)):
                body = "(?:" + body + ")"
            gap = self.padding()
            if gap.startswith("#") or "\n#" in gap:
                gap = " "
            quantifier = self.quantifier(tree.min, tree.max)
            return body + gap + quantifier + ("" if tree.greedy else "?")
        if isinstance(tree, Assert):
            return self.assertion(tree.kind)
        raise TypeError("not a tree node: %r" % (tree,))

    def quantifier(self, low: int, high: Optional[int]) -> str:
        if (low, high) == (0, None):
            return self.pick("*", "{0,}", "{,}")
        if (low, high) == (1, None):
            return self.pick("+", "{1,}", "{01,}")
        if (low, high) == (0, 1):
            return self.pick("?", "{0,1}", "{,1}")
        if high is None:
            return "{%d,}" % low
        if low == high:
            return self.pick("{%d}" % low, "{%d,%d}" % (low, low))
        if low == 0:
            return self.pick("{0,%d}" % high, "{,%d}" % high)
        return "{%d,%d}" % (low, high)

    def assertion(self, kind: str) -> str:
        multiline = "m" in self.flags
        if kind == BOS:
            return "\\A" if multiline else self.pick("^", "\\A")
        if kind == EOS:
            return "\\Z"
        if kind == DOLLAR and not multiline:
            return "$"
        if kind == LINE_START and multiline:
            return "^"
        if kind == LINE_END and multiline:
            return "$"
        if kind == WORD_BOUNDARY:
            return "\\b"
        if kind == NOT_WORD_BOUNDARY:
            return "\\B"
        raise ValueError("%s cannot be written under flags %r" % (kind, self.flags))

    def charset(self, charset: CharSet) -> str:
        if charset == self.dot and not self.chance(0.1):
            return "."
        for escape, members in self.shorthands:
            if charset == members and not self.chance(0.1):
                return escape
        intervals = charset.intervals
        if len(intervals) == 1 and intervals[0][0] == intervals[0][1]:
            if not self.chance(0.1):
                return self.literal(chr(intervals[0][0]))
        return self.character_class(charset)

    def character_class(self, charset: CharSet) -> str:
        """``[...]`` or ``[^...]``, whichever lists fewer intervals, and now and then
        the other one when it is short. The empty set can only be written negated."""
        complement = charset.negate()
        negated = len(complement.intervals) < len(charset.intervals)
        if self.chance(0.2):
            other = charset if negated else complement
            if len(other.intervals) <= 12:
                negated = not negated
        if not complement.intervals:
            negated = False
        if not charset.intervals:
            negated = True
        if negated:
            return "[^" + self.class_body(complement) + "]"
        return "[" + self.class_body(charset) + "]"

    def class_body(self, charset: CharSet) -> str:
        """Items that together cover exactly ``charset``: class escapes where one fits
        inside, then the remaining intervals."""
        pieces = []
        remaining = charset
        for _ in range(3):
            best = None
            for escape, members in self.shorthands:
                if not _is_subset(members, remaining):
                    continue
                rest = remaining.subtract(members)
                if len(rest.intervals) < len(remaining.intervals) or rest.is_empty():
                    if best is None or len(rest.intervals) < len(best[1].intervals):
                        best = (escape, rest)
            if best is None:
                break
            pieces.append(best[0])
            remaining = best[1]
        for low, high in remaining.intervals:
            if low == high:
                pieces.append(self.class_literal(chr(low)))
            elif high == low + 1 and self.chance(0.5):
                pieces.append(self.class_literal(chr(low)) + self.class_literal(chr(high)))
            else:
                pieces.append(
                    self.class_literal(chr(low)) + "-" + self.class_literal(chr(high))
                )
        if self.rng is not None:
            self.rng.shuffle(pieces)
        return "".join(pieces)

    def class_literal(self, char: str) -> str:
        if char in _SPECIAL_INSIDE_CLASS:
            return "\\" + char
        return self.escaped_or_raw(char)

    def literal(self, char: str) -> str:
        if char in _SPECIAL_OUTSIDE_CLASS:
            return "\\" + char
        if self.verbose and (char in _VERBOSE_WHITESPACE or char == "#"):
            if char in _SHORT_ESCAPES:
                return self.pick(_SHORT_ESCAPES[char], self.code_escape(char))
            return "\\" + char
        return self.escaped_or_raw(char)

    def escaped_or_raw(self, char: str) -> str:
        """A spelling of a character that is not special where it stands."""
        code = ord(char)
        printable_ascii = 0x20 <= code < 0x7F
        if self.rng is None:
            if char in _SHORT_ESCAPES:
                return _SHORT_ESCAPES[char]
            return char if printable_ascii else self.code_escape(char)
        # Raw characters, NUL and lone surrogates included, are literals to re.
        options = [char, self.code_escape(char)]
        if printable_ascii:
            options += [char] * 6
            if not char.isalnum():
                options.append("\\" + char)
        if char in _SHORT_ESCAPES:
            options += [_SHORT_ESCAPES[char]] * 2
        if code <= 0o377:
            # Always three digits, so a following literal digit is not absorbed.
            options.append("\\%03o" % code)
        if char in _STABLE_NAMED:
            options.append("\\N{%s}" % unicodedata.name(char))
        return self.rng.choice(options)

    def code_escape(self, char: str) -> str:
        code = ord(char)
        upper = self.chance(0.3)
        if code < 0x100 and not self.chance(0.1):
            text = "\\x%02x" % code
        elif code < 0x10000 and not self.chance(0.1):
            text = "\\u%04x" % code
        else:
            text = "\\U%08x" % code
        if upper:
            text = text[:2] + text[2:].upper()
        return text


def print_tree(tree: Node, flags: str = "", rng: Optional[random.Random] = None) -> str:
    return Printer(flags, rng).node(tree)


def print_generated(
    generated: GeneratedPattern, rng: Optional[random.Random] = None
) -> Tuple[str, str]:
    """Return ``(pattern, flags)``. With an ``rng``, the flags are sometimes moved
    into a leading ``(?...)`` group and the returned flags are then empty."""
    pattern = print_tree(generated.tree, generated.flags, rng)
    flags = generated.flags
    if flags and rng is not None and rng.random() < 0.3:
        letters = list(flags)
        rng.shuffle(letters)
        return "(?" + "".join(letters) + ")" + pattern, ""
    return pattern, flags


# ---------------------------------------------------------------------------------
# (e) Hostile strings.

_PRINTABLE = string.printable
_METACHARACTERS = "()[]{}*+?|^$\\.-,0123456789" + "abdswzAZPN<>=!#:" + "BDSWxuU"
_META_TOKENS = (
    "(", ")", "(?", "(?:", "(?P<", "(?P=", "(?#", "(?=", "(?!", "(?<=", "(?<!", "(?(",
    "(?>", "(?a)", "(?x)", "(?s:", "(?-i:", "[", "[^", "]", "{", "}", "{1,2}", "{,3}",
    "{2,1}", "*", "+", "?", "*?", "++", "|", "^", "$", "\\", "\\b", "\\B", "\\d", "\\A",
    "\\Z", "\\z", "\\1", "\\01", "\\x4", "\\u00e9", "\\N{", "\\N{DIGIT ONE}", "a", "b",
    ".", "-", "0", "9", "#", " ", "\n", ">", "<", "n", "t",
)
_UNICODE_POOLS = (
    (0x00, 0x7F),
    (0x00, 0x1F),
    (0x80, 0x2FF),
    (0xD800, 0xDFFF),
    (0xE000, 0xFFFF),
    (0x10000, MAX_CODE_POINT),
)


def random_printable(rng: random.Random) -> str:
    return "".join(rng.choice(_PRINTABLE) for _ in range(rng.randint(0, 24)))


def random_metacharacters(rng: random.Random) -> str:
    if rng.random() < 0.5:
        return "".join(rng.choice(_METACHARACTERS) for _ in range(rng.randint(0, 20)))
    return "".join(rng.choice(_META_TOKENS) for _ in range(rng.randint(1, 10)))


def random_unicode(rng: random.Random) -> str:
    chars = []
    for _ in range(rng.randint(0, 16)):
        roll = rng.random()
        if roll < 0.2:
            chars.append(rng.choice(_METACHARACTERS))
        elif roll < 0.35:
            chars.append(rng.choice(_META_TOKENS))
        elif roll < 0.45:
            chars.append("\x00")
        else:
            chars.append(random_code_point(rng))
    return "".join(chars)


def random_code_point(rng: random.Random) -> str:
    low, high = rng.choice(_UNICODE_POOLS)
    return chr(rng.randint(low, high))


def mutate(rng: random.Random, pattern: str) -> str:
    """One to three small edits to a pattern: delete, insert, replace, duplicate or
    swap. Starting from valid text lands inputs deep inside constructs, where a
    purely random string rarely reaches."""
    text = pattern
    for _ in range(rng.randint(1, 3)):
        where = rng.randint(0, len(text))
        edit = rng.random()
        if edit < 0.25 and text:
            where = min(where, len(text) - 1)
            text = text[:where] + text[where + 1 :]
        elif edit < 0.55:
            text = text[:where] + rng.choice(_META_TOKENS) + text[where:]
        elif edit < 0.7 and text:
            where = min(where, len(text) - 1)
            if rng.random() < 0.2:
                replacement = random_code_point(rng)
            else:
                replacement = rng.choice(_METACHARACTERS)
            text = text[:where] + replacement + text[where + 1 :]
        elif edit < 0.85 and text:
            end = min(len(text), where + rng.randint(1, 6))
            text = text[:end] + text[where:end] + text[end:]
        elif len(text) >= 2:
            where = min(where, len(text) - 2)
            text = text[:where] + text[where + 1] + text[where] + text[where + 2 :]
    return text


# ---------------------------------------------------------------------------------
# (f) Seed patterns. Every prefix of each is tested as well, so a seed doubles as a
# set of malformed inputs that stop at every possible point.

SEED_PATTERNS: Tuple[str, ...] = (
    # docs/06-test-plan.md section 6.3, the textbook table.
    "(a+)+$",
    "(a|a)*$",
    "(a|aa)+$",
    "(a*)*$",
    "(x(a*)*)*$",
    "^(\\w+\\s?)*$",
    "(?:x+x+)+y",
    "(a|b|ab)*$",
    "(\\d+)*\\.",
    "(a+)+b|a*c",
    "\\s+$",
    ".*.*=.*",
    "a*a*a*a*$",
    "(.*a){8}$",
    "(a+)+",
    "(xa*)*$",
    "(a+b)+",
    # docs/03-regex-dialect.md section 2: supported syntax.
    "a.b",
    "\\.\\a\\f\\n\\r\\t\\v\\\\",
    "\\x41\\u00e9\\U0001F600\\N{LATIN SMALL LETTER E WITH ACUTE}",
    "\\0\\07\\077\\101\\377",
    "\\d\\D\\s\\S\\w\\W",
    "[abc][a-z][^a-z][]abc][^]abc][a\\-z][-az][az-]",
    "[\\d\\s\\w][\\D\\S\\W][\\b][\\x41-\\x5a\\n]",
    "(a)(?:b)(?P<name>c)(?#comment)a|b|",
    "(a|)",
    "a*a*?a+a+?a?a??a{2}a{2}?a{2,}a{2,}?a{,3}a{,3}?a{2,3}a{2,3}?",
    "a{a{}a{x}a{1,2{}",
    "^a$\\A\\Z\\b\\B",
    "(?a)\\w+",
    "(?msx) a b # comment\n [ #] \\ c",
    "(?u)a",
    # docs/03-regex-dialect.md section 4: unsupported constructs.
    "(a+)\\1",
    "(?P<n>a)(?P=n)",
    "(?=a)(?!b)(?<=c)(?<!d)",
    "(a)?(?(1)b|c)",
    "a*+a++a?+a{1,2}+",
    "(?>ab)",
    "(?i)a",
    "(?i:a)(?-i:b)(?s:c)",
    "(?L)a",
    "a\\z",
    # docs/03-regex-dialect.md section 5.1: syntax errors.
    "(a",
    "a)",
    "[a",
    "[z-a]",
    "[\\d-x]",
    "*a",
    "a|*b",
    "(*)",
    "^*",
    "a**",
    "a+*",
    "a{2}{3}",
    "a{3,1}",
    "a{99999999999}",
    "a{4294967294}",
    "a{4294967295}",
    "\\q\\e",
    "a\\",
    "\\x1\\xzz",
    "\\u12",
    "\\U00110000",
    "\\N{NO SUCH NAME}",
    "\\N",
    "\\400",
    "(?",
    "(?Z)",
    "(?P<>a)",
    "(?P<1a>a)",
    "(?P<n>a)(?P<n>b)",
    "(?P<n",
    "(?#abc",
    "a(?s)b",
    "(?z)",
    "(?t)a",
    "(?a)(?u)a",
    "(?<=a*)",
    # docs/06-test-plan.md sections 5.1 and 5.4: empty and ambiguous inputs.
    "",
    " ",
    "()",
    "(?:)",
    "(|)",
    "()*",
    "(()|())*",
    "[]",
    "[^]",
    "a{",
    "a{}",
    "a{,}",
    "a{1,",
    "{1}",
    "[a-]",
    "[-a]",
    "[--a]",
    "[]]",
    "[^]]",
    "\\08",
    "\\012",
    "\\1",
    "\\10",
    "a|",
    "|a",
    "|",
    "$*",
    "\\b+",
)


def long_digit_patterns() -> List[str]:
    """Numbers at and beyond the 4,300 digits int() converts by default, in every
    place the syntax reads a number. Too long to test every truncation of."""
    patterns = []
    for digits in (4300, 4301, 5000):
        number = "1" * digits
        padded = "0" * (digits - 1) + "7"
        patterns += [
            "a{%s}" % number,
            "a{%s}" % padded,
            "a{0,%s}" % number,
            "a{%s,}" % number,
            "a{,%s}" % padded,
            "(a)(?(%s)b)" % number,
            "(a)(?(%s)b)" % padded,
            "(a)\\%s" % number,
            "[\\%s]" % number,
        ]
    return patterns


def truncations(pattern: str) -> List[str]:
    return [pattern[:length] for length in range(len(pattern) + 1)]
