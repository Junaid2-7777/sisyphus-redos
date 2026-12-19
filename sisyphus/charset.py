"""Sets of Unicode code points, and the tables behind \\d, \\s and \\w.

Invariant: a ``CharSet`` holds a sorted tuple of disjoint, non-adjacent, inclusive
``(lo, hi)`` intervals inside ``0..MAX_CODE_POINT``, and nothing can change it after
construction. Because that normal form is unique, two sets with the same members have
equal ``intervals`` tuples and equal hashes, which the automaton relies on for state
identity. Every set operation is a linear merge over intervals; none walks code points.
"""

from __future__ import annotations

import bisect
import string
from typing import TYPE_CHECKING, Callable, Dict, Iterable, List, Optional, Tuple

from sisyphus import limits

if TYPE_CHECKING:
    from sisyphus.budget import Budget

MAX_CODE_POINT = 0x10FFFF

Interval = Tuple[int, int]

# Order in which sample() looks for a representative: readable characters make attack
# strings easier to read in reports, so ASCII letters and digits come first.
_SAMPLE_PREFERENCE = (
    (ord("a"), ord("z")),
    (ord("A"), ord("Z")),
    (ord("0"), ord("9")),
    (0x20, 0x7E),
)

# Enough to recognise a set in a test failure or debugger without flooding the screen
# with the hundreds of intervals in the Unicode \w table.
_REPR_INTERVAL_LIMIT = 8

# Characters that would make the bracket notation in __repr__ ambiguous, plus the quote
# that delimits it.
_REPR_ESCAPED_ASCII = frozenset("\\]^-['")


class CharSet:
    """An immutable, hashable set of code points in interval normal form."""

    __slots__ = ("intervals", "_hash", "_negation")

    EMPTY: CharSet
    ANY: CharSet

    def __init__(self, intervals: Iterable[Interval] = ()) -> None:
        normal = _normalise(intervals)
        object.__setattr__(self, "intervals", normal)
        object.__setattr__(self, "_hash", hash(normal))
        object.__setattr__(self, "_negation", None)

    @classmethod
    def _from_normal(cls, normal: Tuple[Interval, ...]) -> CharSet:
        """Wrap a tuple the caller guarantees is already in normal form. The set
        operations produce normal form by construction, so re-sorting would only
        turn their linear cost into n log n."""
        charset = object.__new__(cls)
        object.__setattr__(charset, "intervals", normal)
        object.__setattr__(charset, "_hash", hash(normal))
        object.__setattr__(charset, "_negation", None)
        return charset

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("CharSet is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("CharSet is immutable")

    def __reduce__(self):
        # The default copy and pickle protocol restores slots with setattr, which
        # immutability forbids; rebuilding through the constructor sidesteps that.
        return (CharSet, (self.intervals,))

    @classmethod
    def from_intervals(cls, intervals: Iterable[Interval]) -> CharSet:
        return cls(intervals)

    @classmethod
    def of(cls, chars: str) -> CharSet:
        return cls((ord(char), ord(char)) for char in chars)

    @classmethod
    def single(cls, code_point: int) -> CharSet:
        return cls(((code_point, code_point),))

    @classmethod
    def range(cls, lo: int, hi: int) -> CharSet:
        return cls(((lo, hi),))

    def union(self, other: CharSet) -> CharSet:
        # Returning an operand unchanged keeps cached negations reachable, which is
        # what makes a class such as [^\W] cheap to repeat.
        if not other.intervals:
            return self
        if not self.intervals:
            return other
        left, right = self.intervals, other.intervals
        merged: List[List[int]] = []
        left_index = right_index = 0
        while left_index < len(left) or right_index < len(right):
            if right_index == len(right) or (
                left_index < len(left) and left[left_index][0] <= right[right_index][0]
            ):
                lo, hi = left[left_index]
                left_index += 1
            else:
                lo, hi = right[right_index]
                right_index += 1
            # Intervals arrive in order of lo, so only the last output interval can
            # touch the next one; adjacency (gap of zero) merges too.
            if merged and lo <= merged[-1][1] + 1:
                if hi > merged[-1][1]:
                    merged[-1][1] = hi
            else:
                merged.append([lo, hi])
        return CharSet._from_normal(tuple((lo, hi) for lo, hi in merged))

    def intersect(self, other: CharSet) -> CharSet:
        left, right = self.intervals, other.intervals
        overlaps: List[Interval] = []
        left_index = right_index = 0
        while left_index < len(left) and right_index < len(right):
            lo = max(left[left_index][0], right[right_index][0])
            hi = min(left[left_index][1], right[right_index][1])
            if lo <= hi:
                overlaps.append((lo, hi))
            # The interval that ends first cannot overlap anything further along the
            # other list, so it is the one to advance past.
            if left[left_index][1] < right[right_index][1]:
                left_index += 1
            else:
                right_index += 1
        # Pieces cut from disjoint, non-adjacent inputs keep a gap between them, so
        # the result is already normal.
        return CharSet._from_normal(tuple(overlaps))

    def negate(self) -> CharSet:
        """The complement over 0..MAX_CODE_POINT. Cached on the set, in both
        directions, because the Unicode tables are hundreds of intervals long and a
        hostile pattern may negate the same one thousands of times."""
        if self._negation is not None:
            return self._negation
        gaps: List[Interval] = []
        next_free = 0
        for lo, hi in self.intervals:
            if lo > next_free:
                gaps.append((next_free, lo - 1))
            next_free = hi + 1
        if next_free <= MAX_CODE_POINT:
            gaps.append((next_free, MAX_CODE_POINT))
        negation = CharSet._from_normal(tuple(gaps))
        object.__setattr__(negation, "_negation", self)
        object.__setattr__(self, "_negation", negation)
        return negation

    def subtract(self, other: CharSet) -> CharSet:
        return self.intersect(other.negate())

    def contains(self, code_point: int) -> bool:
        # (code_point, MAX_CODE_POINT) sorts after every interval starting at or
        # before code_point, so the interval just left of the insertion point is the
        # only one that can hold it.
        index = bisect.bisect_right(self.intervals, (code_point, MAX_CODE_POINT))
        return index > 0 and self.intervals[index - 1][1] >= code_point

    def is_empty(self) -> bool:
        return not self.intervals

    def size(self) -> int:
        return sum(hi - lo + 1 for lo, hi in self.intervals)

    def sample(self) -> Optional[int]:
        """A deterministic representative member, or None for the empty set."""
        if not self.intervals:
            return None
        for preferred_lo, preferred_hi in _SAMPLE_PREFERENCE:
            candidate = self._lowest_member_from(preferred_lo)
            if candidate is not None and candidate <= preferred_hi:
                return candidate
        return self.intervals[0][0]

    def _lowest_member_from(self, start: int) -> Optional[int]:
        index = bisect.bisect_left(self.intervals, (start, start))
        # The interval before the insertion point starts earlier but may still
        # reach start.
        if index > 0 and self.intervals[index - 1][1] >= start:
            return start
        if index < len(self.intervals):
            return self.intervals[index][0]
        return None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, CharSet):
            return NotImplemented
        return self.intervals == other.intervals

    def __ne__(self, other: object) -> bool:
        if not isinstance(other, CharSet):
            return NotImplemented
        return self.intervals != other.intervals

    def __hash__(self) -> int:
        return self._hash

    def __repr__(self) -> str:
        shown = self.intervals[:_REPR_INTERVAL_LIMIT]
        parts = []
        for lo, hi in shown:
            if lo == hi:
                parts.append(_repr_code_point(lo))
            else:
                parts.append(_repr_code_point(lo) + "-" + _repr_code_point(hi))
        body = "".join(parts)
        hidden = len(self.intervals) - len(shown)
        if hidden:
            return "CharSet('[%s...]', %d more intervals)" % (body, hidden)
        return "CharSet('[%s]')" % body


class SetOperations:
    """Intersection and union charged to a work budget, one unit per interval of each
    operand, since that is what they walk. Made per analysis, never global, so its
    memory is freed with it.

    Equal sets are made one object. The first time an operand is met, it is looked
    up by content; if an equal set is already known and is another object, that
    lookup compared them interval by interval, and costs the operand's intervals once.
    After that the object is known, and every lookup is by identity. Results are made
    the known set they equal, at no extra cost, since computing them walked at least
    as many intervals as comparing them does.

    Intersections are remembered, by the identity of the two known sets, because an
    automaton reuses a few sets many times; a remembered one costs nothing. Results
    stop being remembered once they hold ``MAX_CACHED_INTERVALS`` intervals.
    """

    def __init__(self, work: Budget) -> None:
        self.work = work
        self._known: Dict[Tuple[int, int], CharSet] = {}
        # Intervals held by remembered results; an empty result counts one.
        self._cached = 0
        # Content -> the one object kept for it.
        self._by_content: Dict[CharSet, CharSet] = {}
        # id of every object met -> the object kept for its content. ``_met`` keeps
        # those objects alive, so that no id is reused for another set.
        self._by_id: Dict[int, CharSet] = {}
        self._met: List[CharSet] = []

    def canonical(self, charset: CharSet) -> CharSet:
        """The one object kept for ``charset``'s content."""
        found = self._by_id.get(id(charset))
        if found is None:
            found = self._by_content.get(charset)
            if found is None:
                self._by_content[charset] = charset
                found = charset
            else:
                self.work.spend(len(charset.intervals))
            self._by_id[id(charset)] = found
            self._met.append(charset)
        return found

    def _result(self, charset: CharSet) -> CharSet:
        found = self._by_content.get(charset)
        if found is None:
            self._by_content[charset] = charset
            self._by_id[id(charset)] = charset
            self._met.append(charset)
            found = charset
        return found

    def intersect(self, first: CharSet, second: CharSet) -> CharSet:
        first = self.canonical(first)
        second = self.canonical(second)
        key = (id(first), id(second))
        found = self._known.get(key)
        if found is None:
            self.work.spend(len(first.intervals) + len(second.intervals))
            found = self._result(first.intersect(second))
            size = max(1, len(found.intervals))
            if self._cached + size <= limits.MAX_CACHED_INTERVALS:
                self._known[key] = found
                self._cached += size
        return found

    def union(self, first: CharSet, second: CharSet) -> CharSet:
        first = self.canonical(first)
        second = self.canonical(second)
        self.work.spend(len(first.intervals) + len(second.intervals))
        return self._result(first.union(second))


def _repr_code_point(code_point: int) -> str:
    """ASCII-only rendering, because reprs end up in test output on consoles with a
    legacy code page."""
    if 0x20 <= code_point <= 0x7E and chr(code_point) not in _REPR_ESCAPED_ASCII:
        return chr(code_point)
    if code_point <= 0xFF:
        return "\\x%02x" % code_point
    if code_point <= 0xFFFF:
        return "\\u%04x" % code_point
    return "\\U%08x" % code_point


def _normalise(intervals: Iterable[Interval]) -> Tuple[Interval, ...]:
    ordered = []
    for lo, hi in intervals:
        if lo > hi:
            raise ValueError("reversed interval (%d, %d)" % (lo, hi))
        if lo < 0 or hi > MAX_CODE_POINT:
            raise ValueError("interval (%d, %d) outside 0..0x10FFFF" % (lo, hi))
        ordered.append((lo, hi))
    ordered.sort()
    merged: List[List[int]] = []
    for lo, hi in ordered:
        if merged and lo <= merged[-1][1] + 1:
            if hi > merged[-1][1]:
                merged[-1][1] = hi
        else:
            merged.append([lo, hi])
    return tuple((lo, hi) for lo, hi in merged)


CharSet.EMPTY = CharSet()
CharSet.ANY = CharSet(((0, MAX_CODE_POINT),))

_ASCII_DIGIT = CharSet.range(ord("0"), ord("9"))
_ASCII_SPACE = CharSet.of(" \t\n\r\f\v")
_ASCII_WORD = CharSet.of(string.ascii_letters + string.digits + "_")

# The one piece of global mutable state the architecture allows: each Unicode table
# costs a scan of every code point, so it is built on first use and kept for the run.
_unicode_tables: Dict[str, CharSet] = {}


def _scan_all_code_points(predicate: Callable[[str], bool]) -> CharSet:
    """Members of the predicate as intervals, from one pass over all code points.

    The pass runs in C: ``map`` applies the str method to every character and
    ``bytes`` packs the booleans into one byte each. Runs of members are then found
    with ``bytes.find``, so the Python-level loop runs once per interval (a few
    hundred) rather than once per code point (over a million).
    """
    every_code_point = "".join(map(chr, range(MAX_CODE_POINT + 1)))
    membership = bytes(map(predicate, every_code_point))
    runs = []
    run_start = membership.find(1)
    while run_start != -1:
        run_end = membership.find(0, run_start)
        if run_end == -1:
            run_end = len(membership)
        runs.append((run_start, run_end - 1))
        run_start = membership.find(1, run_end)
    return CharSet._from_normal(tuple(runs))


def _unicode_table(name: str, build: Callable[[], CharSet]) -> CharSet:
    table = _unicode_tables.get(name)
    if table is None:
        table = build()
        _unicode_tables[name] = table
    return table


def digit_class(ascii_only: bool) -> CharSet:
    """What CPython's re accepts for \\d: str.isdecimal, or [0-9] under re.ASCII."""
    if ascii_only:
        return _ASCII_DIGIT
    return _unicode_table("digit", lambda: _scan_all_code_points(str.isdecimal))


def space_class(ascii_only: bool) -> CharSet:
    """What CPython's re accepts for \\s: str.isspace, or [ \\t\\n\\r\\f\\v] under
    re.ASCII."""
    if ascii_only:
        return _ASCII_SPACE
    return _unicode_table("space", lambda: _scan_all_code_points(str.isspace))


def word_class(ascii_only: bool) -> CharSet:
    """What CPython's re accepts for \\w: str.isalnum plus underscore, or
    [a-zA-Z0-9_] under re.ASCII."""
    if ascii_only:
        return _ASCII_WORD
    return _unicode_table(
        "word",
        lambda: _scan_all_code_points(str.isalnum).union(CharSet.single(ord("_"))),
    )


_CLASS_ESCAPE_BUILDERS = {"d": digit_class, "s": space_class, "w": word_class}


def class_escape_set(letter: str, ascii_only: bool) -> Optional[CharSet]:
    """The set for the class escape ``\\<letter>`` (d D s S w W), or None for any other
    letter. Negations are cached with the tables: a hostile pattern can contain
    thousands of \\W, and negating the Unicode \\w table walks hundreds of intervals."""
    builder = _CLASS_ESCAPE_BUILDERS.get(letter.lower())
    if builder is None:
        return None
    if letter.islower():
        return builder(ascii_only)
    key = "not %s %s" % (letter.lower(), "ascii" if ascii_only else "unicode")
    return _unicode_table(key, lambda: builder(ascii_only).negate())
