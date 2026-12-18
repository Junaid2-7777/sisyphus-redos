"""Character sets: normal form, algebra, and the Unicode class tables.

Algebra is checked against Python's own ``set`` on a small universe, and the class
tables against CPython's ``re`` for every code point, so no expected value here comes
from ``charset.py`` itself.
"""

from __future__ import annotations

import itertools
import random
import re
import unittest

from sisyphus.charset import (
    MAX_CODE_POINT,
    CharSet,
    digit_class,
    space_class,
    class_escape_set,
    word_class,
)

SMALL_UNIVERSE = range(0, 12)


def as_python_set(charset: CharSet, universe=SMALL_UNIVERSE) -> set:
    return {c for c in universe if charset.contains(c)}


def from_python_set(members) -> CharSet:
    return CharSet.from_intervals((c, c) for c in members)


class NormalFormTests(unittest.TestCase):
    def test_overlapping_intervals_merge(self):
        self.assertEqual(CharSet.from_intervals([(1, 5), (3, 8)]).intervals, ((1, 8),))

    def test_adjacent_intervals_merge(self):
        self.assertEqual(CharSet.from_intervals([(1, 4), (5, 8)]).intervals, ((1, 8),))

    def test_unsorted_and_duplicate_intervals_normalise(self):
        charset = CharSet.from_intervals([(20, 22), (1, 2), (20, 22), (1, 2)])
        self.assertEqual(charset.intervals, ((1, 2), (20, 22)))

    def test_equal_sets_built_differently_are_equal_and_hash_equal(self):
        first = CharSet.from_intervals([(1, 3), (4, 6)])
        second = CharSet.of("".join(map(chr, [6, 5, 4, 3, 2, 1])))
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))

    def test_gap_of_one_keeps_intervals_apart(self):
        self.assertEqual(
            CharSet.from_intervals([(1, 3), (5, 6)]).intervals, ((1, 3), (5, 6))
        )

    def test_reversed_interval_is_refused(self):
        with self.assertRaises(ValueError):
            CharSet.from_intervals([(5, 1)])

    def test_out_of_range_code_points_are_refused(self):
        with self.assertRaises(ValueError):
            CharSet.from_intervals([(-1, 3)])
        with self.assertRaises(ValueError):
            CharSet.from_intervals([(0, MAX_CODE_POINT + 1)])


class AlgebraAgainstPythonSetTests(unittest.TestCase):
    """Every subset of a 12-element universe is too many; a seeded sample of pairs
    covers empty, full, single, interleaved and adjacent shapes."""

    def setUp(self):
        rng = random.Random(20261218)
        shapes = [set(), set(SMALL_UNIVERSE), {0}, {11}, {0, 11}, {3, 4, 5}, {2, 4, 6}]
        shapes += [
            {c for c in SMALL_UNIVERSE if rng.random() < 0.5} for _ in range(25)
        ]
        self.pairs = list(itertools.product(shapes, repeat=2))

    def test_union(self):
        for left, right in self.pairs:
            result = from_python_set(left).union(from_python_set(right))
            self.assertEqual(as_python_set(result), left | right)

    def test_intersect(self):
        for left, right in self.pairs:
            result = from_python_set(left).intersect(from_python_set(right))
            self.assertEqual(as_python_set(result), left & right)

    def test_negate_within_universe(self):
        for left, _ in self.pairs:
            result = from_python_set(left).negate()
            self.assertEqual(as_python_set(result), set(SMALL_UNIVERSE) - left)

    def test_double_negation_is_identity(self):
        for left, _ in self.pairs:
            charset = from_python_set(left)
            self.assertEqual(charset.negate().negate(), charset)

    def test_de_morgan(self):
        for left, right in self.pairs:
            a, b = from_python_set(left), from_python_set(right)
            self.assertEqual(a.union(b).negate(), a.negate().intersect(b.negate()))

    def test_subtract(self):
        for left, right in self.pairs:
            result = from_python_set(left).subtract(from_python_set(right))
            self.assertEqual(as_python_set(result), left - right)


class EdgeTests(unittest.TestCase):
    def test_empty_set(self):
        self.assertTrue(CharSet.EMPTY.is_empty())
        self.assertFalse(CharSet.EMPTY.contains(0))
        self.assertEqual(CharSet.EMPTY.negate(), CharSet.ANY)

    def test_full_set_contains_both_ends(self):
        self.assertTrue(CharSet.ANY.contains(0))
        self.assertTrue(CharSet.ANY.contains(MAX_CODE_POINT))
        self.assertEqual(CharSet.ANY.negate(), CharSet.EMPTY)

    def test_surrogates_are_ordinary_members(self):
        charset = CharSet.range(0xD800, 0xDFFF)
        self.assertTrue(charset.contains(0xD800))
        self.assertTrue(charset.contains(0xDFFF))
        self.assertFalse(charset.contains(0xE000))

    def test_size(self):
        self.assertEqual(CharSet.ANY.size(), MAX_CODE_POINT + 1)
        self.assertEqual(CharSet.of("abcx").size(), 4)


class SampleTests(unittest.TestCase):
    def test_sample_prefers_lowercase_ascii_letters(self):
        self.assertEqual(CharSet.of("Z9qa").sample(), ord("a"))

    def test_sample_then_uppercase_then_digits(self):
        self.assertEqual(CharSet.of("9Q").sample(), ord("Q"))
        self.assertEqual(CharSet.of("9!").sample(), ord("9"))

    def test_sample_then_printable_ascii(self):
        self.assertEqual(CharSet.of("~\x00").sample(), ord("~"))

    def test_sample_falls_back_to_lowest_code_point(self):
        self.assertEqual(CharSet.of("\u20ac\x00").sample(), 0)

    def test_sample_of_empty_set_is_none(self):
        self.assertIsNone(CharSet.EMPTY.sample())

    def test_sample_is_always_a_member(self):
        rng = random.Random(7)
        for _ in range(200):
            lo = rng.randrange(0, MAX_CODE_POINT)
            hi = min(MAX_CODE_POINT, lo + rng.randrange(0, 50))
            charset = CharSet.range(lo, hi)
            self.assertTrue(charset.contains(charset.sample()))


class ConstructorTests(unittest.TestCase):
    def test_single_is_one_code_point_interval(self):
        self.assertEqual(CharSet.single(0x41).intervals, ((0x41, 0x41),))
        self.assertEqual(CharSet.single(0).intervals, ((0, 0),))
        self.assertEqual(
            CharSet.single(MAX_CODE_POINT).intervals, ((MAX_CODE_POINT, MAX_CODE_POINT),)
        )

    def test_single_out_of_range_is_refused(self):
        with self.assertRaises(ValueError):
            CharSet.single(-1)
        with self.assertRaises(ValueError):
            CharSet.single(MAX_CODE_POINT + 1)

    def test_range_of_one_equals_single(self):
        self.assertEqual(CharSet.range(5, 5), CharSet.single(5))

    def test_range_over_everything_equals_any(self):
        self.assertEqual(CharSet.range(0, MAX_CODE_POINT), CharSet.ANY)

    def test_range_reversed_or_out_of_range_is_refused(self):
        with self.assertRaises(ValueError):
            CharSet.range(5, 4)
        with self.assertRaises(ValueError):
            CharSet.range(0, MAX_CODE_POINT + 1)
        with self.assertRaises(ValueError):
            CharSet.range(-1, 0)

    def test_empty_inputs_give_the_empty_set(self):
        self.assertEqual(CharSet.of(""), CharSet.EMPTY)
        self.assertEqual(CharSet.from_intervals([]), CharSet.EMPTY)
        self.assertEqual(CharSet.EMPTY.size(), 0)

    def test_equality_with_other_types_is_false(self):
        self.assertNotEqual(CharSet.EMPTY, ())
        self.assertNotEqual(CharSet.of("a"), "a")


class ImmutabilityTests(unittest.TestCase):
    def test_attributes_cannot_be_assigned(self):
        charset = CharSet.of("ab")
        with self.assertRaises(AttributeError):
            charset.intervals = ((0, 0),)
        with self.assertRaises(AttributeError):
            charset.extra = 1
        self.assertEqual(charset.intervals, ((ord("a"), ord("b")),))

    def test_usable_as_dict_key(self):
        table = {CharSet.of("ab"): "first"}
        self.assertEqual(table[CharSet.range(ord("a"), ord("b"))], "first")

    def test_copy_and_pickle_round_trip(self):
        import copy
        import pickle

        charset = CharSet.from_intervals([(1, 3), (10, 20)])
        self.assertEqual(copy.copy(charset), charset)
        self.assertEqual(copy.deepcopy(charset), charset)
        self.assertEqual(pickle.loads(pickle.dumps(charset)), charset)


class SubtractEdgeTests(unittest.TestCase):
    def setUp(self):
        self.charset = CharSet.from_intervals(
            [(0, 3), (50, 60), (MAX_CODE_POINT, MAX_CODE_POINT)]
        )

    def test_subtract_empty_is_identity(self):
        self.assertEqual(self.charset.subtract(CharSet.EMPTY), self.charset)

    def test_subtract_everything_is_empty(self):
        self.assertEqual(self.charset.subtract(CharSet.ANY), CharSet.EMPTY)

    def test_empty_minus_anything_is_empty(self):
        self.assertEqual(CharSet.EMPTY.subtract(self.charset), CharSet.EMPTY)

    def test_everything_minus_a_set_is_its_complement(self):
        # Expected intervals are the gaps of self.charset written out by hand.
        self.assertEqual(
            CharSet.ANY.subtract(self.charset).intervals,
            ((4, 49), (61, MAX_CODE_POINT - 1)),
        )


class TopOfRangeTests(unittest.TestCase):
    """The small-universe algebra tests never reach MAX_CODE_POINT, where negate has
    to stop; this repeats them on the last twelve code points."""

    TOP_UNIVERSE = range(MAX_CODE_POINT - 11, MAX_CODE_POINT + 1)

    def test_negate_and_union_against_python_set(self):
        rng = random.Random(20261219)
        universe = self.TOP_UNIVERSE
        shapes = [set(), set(universe), {MAX_CODE_POINT}, {MAX_CODE_POINT - 11}]
        shapes += [
            {c for c in universe if rng.random() < 0.5} for _ in range(20)
        ]
        for left, right in itertools.product(shapes, repeat=2):
            a, b = from_python_set(left), from_python_set(right)
            self.assertEqual(as_python_set(a.negate(), universe), set(universe) - left)
            self.assertEqual(as_python_set(a.union(b), universe), left | right)
            self.assertEqual(as_python_set(a.intersect(b), universe), left & right)

    def test_negate_of_ends(self):
        self.assertEqual(CharSet.single(0).negate().intervals, ((1, MAX_CODE_POINT),))
        top_only = CharSet.single(MAX_CODE_POINT)
        self.assertEqual(top_only.negate().intervals, ((0, MAX_CODE_POINT - 1),))

    def test_contains_beyond_last_interval(self):
        charset = CharSet.range(10, 20)
        self.assertFalse(charset.contains(21))
        self.assertFalse(charset.contains(9))
        self.assertFalse(charset.contains(MAX_CODE_POINT))


class SampleBoundaryTests(unittest.TestCase):
    def test_lowercase_preferred_inside_a_wider_interval(self):
        # 0x60 is a backtick: printable, but a-z (from 0x61) comes first.
        self.assertEqual(CharSet.range(0x60, 0x7A).sample(), ord("a"))

    def test_punctuation_between_letter_ranges(self):
        # 0x5B..0x60 is the punctuation between Z and a, so the lowest printable wins.
        self.assertEqual(CharSet.range(0x5B, 0x60).sample(), 0x5B)

    def test_printable_ascii_beats_lower_non_ascii(self):
        self.assertEqual(CharSet.of("\u20ac~").sample(), ord("~"))

    def test_interval_reaching_into_preferred_range(self):
        self.assertEqual(CharSet.range(0, ord("c")).sample(), ord("a"))


class ReprTests(unittest.TestCase):
    def test_simple_range_reads_as_a_class(self):
        self.assertEqual(repr(CharSet.range(ord("a"), ord("z"))), "CharSet('[a-z]')")

    def test_repr_is_ascii_for_awkward_members(self):
        awkward = CharSet.of(
            "\x00\n'\\]^-[\u00e9\u20ac\ud800\U0001f600\U0010ffff"
        )
        text = repr(awkward)
        self.assertTrue(all(ord(c) < 0x80 for c in text), text)
        self.assertTrue(all(c.isprintable() for c in text), text)

    def test_repr_of_huge_set_is_bounded(self):
        many_intervals = CharSet.from_intervals((n, n) for n in range(0, 20000, 2))
        self.assertLess(len(repr(many_intervals)), 300)
        self.assertLess(len(repr(word_class(ascii_only=False))), 300)

    def test_different_small_sets_have_different_reprs(self):
        self.assertNotEqual(repr(CharSet.of("-")), repr(CharSet.of("\\")))
        self.assertNotEqual(repr(CharSet.EMPTY), repr(CharSet.of(" ")))


def members_matched_by_re(class_escape: str, flags: int) -> CharSet:
    """The set of code points CPython's re accepts for a class escape, built from re
    itself so it is independent of charset.py."""
    everything = "".join(map(chr, range(MAX_CODE_POINT + 1)))
    pattern = re.compile(class_escape, flags)
    return CharSet.from_intervals((m.start(), m.start()) for m in pattern.finditer(everything))


class UnicodeTablesAgainstReTests(unittest.TestCase):
    """Claim: \\d, \\s, \\w and their ASCII variants accept exactly the code points
    CPython's re accepts, checked for all 1,114,112 code points."""

    def check(self, escape: str, ascii_only: bool, ours: CharSet):
        flags = re.ASCII if ascii_only else 0
        self.assertEqual(ours, members_matched_by_re(escape, flags))

    def test_digit_unicode(self):
        self.check(r"\d", False, digit_class(ascii_only=False))

    def test_digit_ascii(self):
        self.check(r"\d", True, digit_class(ascii_only=True))

    def test_space_unicode(self):
        self.check(r"\s", False, space_class(ascii_only=False))

    def test_space_ascii(self):
        self.check(r"\s", True, space_class(ascii_only=True))

    def test_word_unicode(self):
        self.check(r"\w", False, word_class(ascii_only=False))

    def test_word_ascii(self):
        self.check(r"\w", True, word_class(ascii_only=True))

    def test_tables_are_built_once_and_cached(self):
        self.assertIs(word_class(ascii_only=False), word_class(ascii_only=False))


if __name__ == "__main__":
    unittest.main()


class ClassEscapeSetTests(unittest.TestCase):
    """class_escape_set maps \\d \\D \\s \\S \\w \\W to sets; the uppercase forms are
    complements (Python's re documentation for \\D, \\S, \\W)."""

    def test_lowercase_letters_give_the_class_tables(self):
        for ascii_only in (False, True):
            self.assertEqual(class_escape_set("d", ascii_only), digit_class(ascii_only))
            self.assertEqual(class_escape_set("s", ascii_only), space_class(ascii_only))
            self.assertEqual(class_escape_set("w", ascii_only), word_class(ascii_only))

    def test_uppercase_letters_give_complements(self):
        for ascii_only in (False, True):
            self.assertEqual(class_escape_set("D", ascii_only), digit_class(ascii_only).negate())
            self.assertEqual(class_escape_set("S", ascii_only), space_class(ascii_only).negate())
            self.assertEqual(class_escape_set("W", ascii_only), word_class(ascii_only).negate())

    def test_complements_are_built_once(self):
        self.assertIs(class_escape_set("W", False), class_escape_set("W", False))

    def test_other_letters_give_none(self):
        for letter in "abAZxX0":
            self.assertIsNone(class_escape_set(letter, False))
