"""The alphabet of T: ``alphabet.atoms`` partitions every code point into the atoms
docs/05-architecture.md section 5.4 defines.

What this module checks:

- The atoms are non-empty, pairwise disjoint, their union is ``CharSet.ANY``, and they
  are sorted by smallest code point.
- Every character set that appears in ``T`` (each state's ``charset``, each transition
  label, each ``Accept``'s ``label`` when it is not ``None`` and its ``next_chars``)
  either contains an atom or is disjoint from it.
- The atoms are exactly what the refinement of section 5.4 produces. Refining ``ANY`` by
  each set ``L`` (``A`` becomes ``A & L`` and ``A - L``, empty parts dropped) puts two
  characters in one atom exactly when every set of ``T`` contains both or neither, so
  the result does not depend on the order the sets are met in, only its sort does. An
  atom need not be one interval: the characters outside every set of ``T`` (below and
  above them) form one atom.
- Going over ``MAX_ALPHABET_ATOMS`` raises ``AnalysisBudgetExceeded`` named
  ``alphabet atoms``; exactly at the limit completes. Set operations are charged to
  ``MAX_CHARSET_WORK``.

Where expected values come from:

- Every pinned tuple of atoms is worked out by hand from the refinement rule, over the
  sets listed in the comment beside the case. For automata built from patterns, the
  sets of ``T`` were read off the construction rules of section 5.2 by hand; each such
  test also asserts the sets it relies on, so a change in ``build_automaton`` shows up
  as that assertion failing, not as a wrong atom.
- ``membership_classes`` below is an independent oracle: it cuts the code points at
  every interval boundary of every set of ``T`` and groups the pieces by which sets
  contain them. It shares no code with ``sisyphus.alphabet``. ``TestOracle`` checks it
  on the hand-worked cases before the property tests trust it.
- Nothing here was obtained by running ``sisyphus.alphabet``.
"""

from __future__ import annotations

import contextlib
import unittest
from typing import Dict, Iterator, List, Optional, Sequence, Tuple
from unittest import mock

from sisyphus import alphabet, limits
from sisyphus.alphabet import atoms
from sisyphus.automaton import Accept, Automaton, State, Transition, build_automaton
from sisyphus.charset import MAX_CODE_POINT, CharSet, word_class
from sisyphus.errors import AnalysisBudgetExceeded, SisyphusError
from sisyphus.parser import parse
from sisyphus.program import build_program

ANY = CharSet.ANY
NEWLINE = CharSet.of("\n")
DOT = NEWLINE.negate()


def chars(text: str) -> CharSet:
    return CharSet.of(text)


def span(first: str, last: str) -> CharSet:
    return CharSet.range(ord(first), ord(last))


def outside(*sets: CharSet) -> CharSet:
    """Every code point in none of ``sets``."""
    union = CharSet.EMPTY
    for charset in sets:
        union = union.union(charset)
    return union.negate()


def hand_built(
    state_sets: Sequence[CharSet],
    edges: Sequence[Tuple[int, CharSet, int]] = (),
    accepts: Sequence[Tuple[int, Accept]] = (),
    initial: Tuple[int, ...] = (0,),
    initial_accepts: Tuple[Accept, ...] = (),
    retry: Optional[int] = None,
) -> Automaton:
    """An ``Automaton`` with the given state sets, ``(source, label, target)`` edges and
    ``(state, Accept)`` accepts, each kept in the order given. Instructions are
    placeholders: ``atoms`` reads only character sets."""
    transitions: List[List[Transition]] = [[] for _ in state_sets]
    for source, label, target in edges:
        transitions[source].append(Transition(target, label))
    state_accepts: List[List[Accept]] = [[] for _ in state_sets]
    for owner, accept in accepts:
        state_accepts[owner].append(accept)
    return Automaton(
        states=tuple(
            State(None if index == retry else index, charset, 1)
            for index, charset in enumerate(state_sets)
        ),
        transitions=tuple(tuple(found) for found in transitions),
        initial=initial if state_sets else (),
        accepts=tuple(tuple(found) for found in state_accepts),
        initial_accepts=initial_accepts,
        retry=retry,
    )


def from_pattern(pattern: str, mode: str, flags: str = "") -> Automaton:
    return build_automaton(build_program(parse(pattern, flags), analysis=True), mode)


def sets_of(automaton: Automaton) -> List[CharSet]:
    """Every character set of T that section 5.4 names, in the order it names them.

    SPEC: section 5.4 says "every ``Accept``'s ``label`` when not ``None`` and its
    ``next_chars``". Only ``initial_accepts`` have a ``None`` label, so the clause only
    makes sense if ``initial_accepts`` are included; this reading includes them."""
    found: List[CharSet] = [state.charset for state in automaton.states]
    for outgoing in automaton.transitions:
        found.extend(transition.label for transition in outgoing)
    every_accept: List[Accept] = []
    for owned in automaton.accepts:
        every_accept.extend(owned)
    every_accept.extend(automaton.initial_accepts)
    for accept in every_accept:
        if accept.label is not None:
            found.append(accept.label)
        found.append(accept.next_chars)
    return found


def membership_classes(sets: Sequence[CharSet]) -> Tuple[CharSet, ...]:
    """The oracle: code points grouped by exactly which of ``sets`` contain them,
    sorted by smallest code point. Membership is constant between consecutive interval
    boundaries, so testing one code point per piece is enough."""
    cuts = {0, MAX_CODE_POINT + 1}
    for charset in sets:
        for lo, hi in charset.intervals:
            cuts.add(lo)
            cuts.add(hi + 1)
    ordered = sorted(cuts)
    groups: Dict[Tuple[bool, ...], List[Tuple[int, int]]] = {}
    for lo, next_lo in zip(ordered, ordered[1:]):
        signature = tuple(charset.contains(lo) for charset in sets)
        groups.setdefault(signature, []).append((lo, next_lo - 1))
    classes = [CharSet(pieces) for pieces in groups.values()]
    classes.sort(key=lambda charset: charset.intervals[0][0])
    return tuple(classes)


@contextlib.contextmanager
def patched_limit(name: str, value: int) -> Iterator[None]:
    """Set limit ``name`` to ``value`` in ``sisyphus.limits``, and in
    ``sisyphus.alphabet`` too if it imported the name."""
    with contextlib.ExitStack() as stack:
        for module in (limits, alphabet):
            if hasattr(module, name):
                stack.enter_context(mock.patch.object(module, name, value))
        yield


# ---------------------------------------------------------------------------------
# Hand-built automata with their atoms, each worked out from the refinement rule.

# No states, no accepts: nothing refines ANY.
EMPTY = hand_built([])
EMPTY_ATOMS = (ANY,)

# A RETRY-only automaton: every set is ANY, and ANY splits nothing (ANY - ANY is empty
# and dropped).
RETRY_ONLY = hand_built([ANY], edges=[(0, ANY, 0)], retry=0)
RETRY_ONLY_ATOMS = (ANY,)

# State 0 [a-c] -> state 1 [b-d] on [b-c]. Sets met: [a-c], [b-d], [b-c].
#   start            {ANY}
#   by [a-c]         {[a-c], ANY-[a-c]}
#   by [b-d]         [a-c] -> [b-c], [a];  ANY-[a-c] -> [d], ANY-[a-d]
#   by [b-c]         splits nothing ([b-c] is already an atom; the others are disjoint)
# Below a and above d share one atom: both are in none of the sets.
# Sorted by smallest code point: ANY-[a-d] (0), a (0x61), [b-c] (0x62), d (0x64).
OVERLAP = hand_built([span("a", "c"), span("b", "d")], edges=[(0, span("b", "c"), 1)])
OVERLAP_ATOMS = (
    outside(span("a", "d")),
    chars("a"),
    span("b", "c"),
    chars("d"),
)

# An accept label as the only set that splits [a-z]: state [a-z], accept label [m],
# next_chars ANY. By [a-z]: {[a-z], rest}; by [m]: [a-z] -> m, [a-l n-z]; ANY splits
# nothing. [a-l] and [n-z] are one atom (in [a-z], not in [m]).
ACCEPT_LABEL = hand_built(
    [span("a", "z")], accepts=[(0, Accept(chars("m"), ANY, True))]
)
ACCEPT_LABEL_ATOMS = (
    outside(span("a", "z")),
    span("a", "l").union(span("n", "z")),
    chars("m"),
)

# next_chars as the only source of a split: state [a], accept label [a], next_chars
# [0-9], at_end false. Sets: [a], [a], [0-9]. Atoms: rest (0), [0-9] (0x30), a (0x61).
NEXT_CHARS = hand_built(
    [chars("a")], accepts=[(0, Accept(chars("a"), span("0", "9"), False))]
)
NEXT_CHARS_ATOMS = (outside(chars("a"), span("0", "9")), span("0", "9"), chars("a"))

# Only initial_accepts carry a set: no states, one Accept(None, [\n], True), as T of
# `$` in match mode has. SPEC: read as included (see sets_of). The None label is
# skipped; next_chars [\n] splits ANY into [\n] and everything else.
INITIAL_ACCEPTS_ONLY = hand_built([], initial_accepts=(Accept(None, NEWLINE, True),))
INITIAL_ACCEPTS_ONLY_ATOMS = (DOT, NEWLINE)

# Far-apart sets: state [x] -> state [U+10000-U+10FFFF] on that range. Atoms: rest
# (0..0x77 and 0x79..0xFFFF, smallest 0), x (0x78), the astral planes (0x10000).
ASTRAL = CharSet.range(0x10000, MAX_CODE_POINT)
FAR_APART = hand_built([chars("x"), ASTRAL], edges=[(0, ASTRAL, 1)])
FAR_APART_ATOMS = (outside(chars("x"), ASTRAL), chars("x"), ASTRAL)

# Repeated equal sets add no atom: two states [a], the edge between them [a], an accept
# on [a]. Atoms: rest, a.
REPEATED = hand_built(
    [chars("a"), chars("a")],
    edges=[(0, chars("a"), 1)],
    accepts=[(1, Accept(chars("a"), ANY, True))],
)
REPEATED_ATOMS = (outside(chars("a")), chars("a"))

# An atom made of the two ends of the code space: state [0-5 and U+10FFFF]. Its
# complement starts at 6. Sorted by smallest code point, the two-interval atom (0)
# comes first.
ENDS = CharSet(((0, 5), (MAX_CODE_POINT, MAX_CODE_POINT)))
TWO_ENDS = hand_built([ENDS])
TWO_ENDS_ATOMS = (ENDS, ENDS.negate())

# Every kind of set at once, nested: states [a-f] and ANY (RETRY-like, last), edges
# [a-f] -> [a-f] on [b-e], RETRY -> state 0 on ANY, RETRY -> RETRY on ANY; accept on
# state 0 with label [c-d] and next_chars [e-z]. Sets in order: [a-f], ANY, [b-e], ANY,
# ANY, [c-d], [e-z].
#   by [a-f]   {[a-f], rest}
#   by [b-e]   [a-f] -> [b-e], [a f]
#   by [c-d]   [b-e] -> [c-d], [b e]
#   by [e-z]   [b e] -> [e], [b];  [a f] -> [f], [a];  rest -> [g-z], rest-[g-z]
# Atoms: rest-[a-z] (0), a, b, [c-d], e, f, [g-z].
NESTED = hand_built(
    [span("a", "f"), ANY],
    edges=[(0, span("b", "e"), 0), (1, ANY, 0), (1, ANY, 1)],
    accepts=[(0, Accept(span("c", "d"), span("e", "z"), False))],
    initial=(0, 1),
    retry=1,
)
NESTED_ATOMS = (
    outside(span("a", "z")),
    chars("a"),
    chars("b"),
    span("c", "d"),
    chars("e"),
    chars("f"),
    span("g", "z"),
)

HAND_CASES = (
    ("empty", EMPTY, EMPTY_ATOMS),
    ("retry only", RETRY_ONLY, RETRY_ONLY_ATOMS),
    ("overlap", OVERLAP, OVERLAP_ATOMS),
    ("accept label", ACCEPT_LABEL, ACCEPT_LABEL_ATOMS),
    ("next chars", NEXT_CHARS, NEXT_CHARS_ATOMS),
    ("initial accepts only", INITIAL_ACCEPTS_ONLY, INITIAL_ACCEPTS_ONLY_ATOMS),
    ("far apart", FAR_APART, FAR_APART_ATOMS),
    ("repeated", REPEATED, REPEATED_ATOMS),
    ("two ends", TWO_ENDS, TWO_ENDS_ATOMS),
    ("nested", NESTED, NESTED_ATOMS),
)

# Patterns for the property tests, over all three modes. They mix single characters,
# ranges, negated classes, ., \b, $, Unicode classes and loops.
PROPERTY_PATTERNS = (
    ("a", ""),
    ("ab|ac", ""),
    ("(a+)+b", ""),
    ("[a-c]+[b-d]", ""),
    ("\\d+\\.\\d+", "a"),
    ("[^a]*a", ""),
    ("^\\s*$", "a"),
    ("(?:x|y)*z", ""),
    ("\\bfoo\\b", "a"),
    (".*a$", "m"),
    ("[\\x00-\\x7f]+[\\u0100-\\uffff]", ""),
    ("\\w+@\\w+", ""),
)


class AtomAssertions(unittest.TestCase):
    def assert_partition(self, found: Tuple[CharSet, ...]) -> None:
        self.assertIsInstance(found, tuple)
        self.assertGreater(len(found), 0)
        union = CharSet.EMPTY
        for atom in found:
            self.assertIsInstance(atom, CharSet)
            self.assertFalse(atom.is_empty(), "empty atom in %r" % (found,))
        for index, first in enumerate(found):
            for second in found[index + 1 :]:
                self.assertTrue(
                    first.intersect(second).is_empty(),
                    "atoms %r and %r overlap" % (first, second),
                )
            union = union.union(first)
        self.assertEqual(union, ANY)
        smallest = [atom.intervals[0][0] for atom in found]
        self.assertEqual(smallest, sorted(smallest))

    def assert_respects(self, automaton: Automaton, found: Tuple[CharSet, ...]) -> None:
        for charset in sets_of(automaton):
            for atom in found:
                common = charset.intersect(atom)
                self.assertTrue(
                    common.is_empty() or common == atom,
                    "%r splits atom %r" % (charset, atom),
                )


class TestOracle(AtomAssertions):
    """The oracle agrees with every hand-worked case, so the property tests below can
    trust it."""

    def test_oracle_matches_hand_cases(self):
        for name, automaton, expected in HAND_CASES:
            with self.subTest(name):
                self.assertEqual(membership_classes(sets_of(automaton)), expected)

    def test_hand_cases_are_partitions(self):
        for name, automaton, expected in HAND_CASES:
            with self.subTest(name):
                self.assert_partition(expected)
                self.assert_respects(automaton, expected)


class TestHandBuilt(AtomAssertions):
    def check(self, automaton: Automaton, expected: Tuple[CharSet, ...]) -> None:
        found = atoms(automaton)
        self.assertEqual(found, expected)
        self.assert_partition(found)
        self.assert_respects(automaton, found)

    def test_no_sets_give_one_atom(self):
        self.check(EMPTY, EMPTY_ATOMS)

    def test_any_splits_nothing(self):
        self.check(RETRY_ONLY, RETRY_ONLY_ATOMS)

    def test_overlapping_state_sets_and_label(self):
        # The case in the comment above OVERLAP: four atoms, not five.
        self.check(OVERLAP, OVERLAP_ATOMS)

    def test_accept_label_splits(self):
        self.check(ACCEPT_LABEL, ACCEPT_LABEL_ATOMS)

    def test_accept_next_chars_split(self):
        self.check(NEXT_CHARS, NEXT_CHARS_ATOMS)

    def test_initial_accepts_next_chars_split(self):
        # SPEC: initial_accepts read as included (see sets_of).
        self.check(INITIAL_ACCEPTS_ONLY, INITIAL_ACCEPTS_ONLY_ATOMS)

    def test_far_apart_sets(self):
        self.check(FAR_APART, FAR_APART_ATOMS)

    def test_repeated_sets_add_no_atom(self):
        self.check(REPEATED, REPEATED_ATOMS)

    def test_atom_of_two_intervals_sorts_by_its_smallest(self):
        self.check(TWO_ENDS, TWO_ENDS_ATOMS)

    def test_every_kind_of_set_together(self):
        self.check(NESTED, NESTED_ATOMS)

    def test_same_automaton_same_atoms(self):
        self.assertEqual(atoms(NESTED), atoms(NESTED))


class TestPatterns(AtomAssertions):
    def test_single_character_in_both_modes(self):
        # `a` match: one state [a], no transitions, Accept([a], ANY, True). Search:
        # RETRY (ANY) added, RETRY -> state on ANY and RETRY -> RETRY on ANY. Either
        # way the sets are [a] and ANY: atoms rest, a.
        expected = (outside(chars("a")), chars("a"))
        for mode in ("match", "fullmatch", "search"):
            with self.subTest(mode):
                automaton = from_pattern("a", mode)
                self.assertEqual(set(sets_of(automaton)), {chars("a"), ANY})
                self.assertEqual(atoms(automaton), expected)

    def test_dot_gives_an_atom_of_two_intervals(self):
        # `.` match: state DOT ([^\n]), Accept(DOT, ANY, True). Atoms: DOT (smallest
        # 0, intervals 0-9 and 11-max) then [\n] (10).
        automaton = from_pattern(".", "match")
        self.assertEqual(set(sets_of(automaton)), {DOT, ANY})
        self.assertEqual(atoms(automaton), (DOT, NEWLINE))

    def test_word_boundary_next_chars(self):
        # `a\b` with flag a, match: state [a]; after a, \b's first branch needs prev in
        # W (a is) and next not in W or the end: Accept([a], not-W, True). The second
        # branch needs prev not in W, which a is not: dead. Sets [a], [a], not-W.
        # By [a]: {a, rest}; by not-W: rest -> not-W, W-[a]. Sorted: not-W (0),
        # W-[a] (0x30, the digit 0), a (0x61).
        word = word_class(True)
        automaton = from_pattern("a\\b", "match", "a")
        self.assertEqual(set(sets_of(automaton)), {chars("a"), word.negate()})
        self.assertEqual(
            atoms(automaton),
            (word.negate(), word.intersect(chars("a").negate()), chars("a")),
        )

    def test_loop_into_overlapping_class(self):
        # `[a-c]+[b-d]` match: state [a-c] -> itself and -> state [b-d], both on
        # [a-c]; Accept([b-d], ANY, True). Sets [a-c], [b-d], ANY: the OVERLAP atoms.
        automaton = from_pattern("[a-c]+[b-d]", "match")
        self.assertEqual(set(sets_of(automaton)), {span("a", "c"), span("b", "d"), ANY})
        self.assertEqual(atoms(automaton), OVERLAP_ATOMS)

    def test_dollar_alone_has_only_initial_accepts(self):
        # `$` match: no states; initial_accepts holds Accept(None, [\n], True).
        # SPEC: read as included, so the atoms are [^\n] and [\n].
        automaton = from_pattern("$", "match")
        self.assertEqual(automaton.states, ())
        self.assertEqual(atoms(automaton), (DOT, NEWLINE))

    def test_properties_on_patterns(self):
        for pattern, flags in PROPERTY_PATTERNS:
            for mode in ("match", "fullmatch", "search"):
                with self.subTest(pattern=pattern, flags=flags, mode=mode):
                    automaton = from_pattern(pattern, mode, flags)
                    found = atoms(automaton)
                    self.assert_partition(found)
                    self.assert_respects(automaton, found)
                    self.assertEqual(found, membership_classes(sets_of(automaton)))


class TestBudget(unittest.TestCase):
    def assert_budget_error(self, err: AnalysisBudgetExceeded, name: str, maximum: int) -> None:
        self.assertIsInstance(err, SisyphusError)
        self.assertEqual(err.limit, limits.LIMIT_NAMES[name])
        self.assertEqual(err.limit, {
            "MAX_ALPHABET_ATOMS": "alphabet atoms",
            "MAX_CHARSET_WORK": "character set work",
        }[name])
        self.assertEqual(err.maximum, maximum)
        self.assertGreater(err.value, maximum)

    def test_exactly_the_atom_limit_completes(self):
        # NESTED has 7 atoms (hand-worked above); OVERLAP has 4.
        with patched_limit("MAX_ALPHABET_ATOMS", 7):
            self.assertEqual(atoms(NESTED), NESTED_ATOMS)
        with patched_limit("MAX_ALPHABET_ATOMS", 4):
            self.assertEqual(atoms(OVERLAP), OVERLAP_ATOMS)

    def test_one_atom_over_the_limit_raises(self):
        for automaton, maximum in ((NESTED, 6), (OVERLAP, 3)):
            with self.subTest(maximum=maximum):
                with patched_limit("MAX_ALPHABET_ATOMS", maximum):
                    with self.assertRaises(AnalysisBudgetExceeded) as caught:
                        atoms(automaton)
                self.assert_budget_error(caught.exception, "MAX_ALPHABET_ATOMS", maximum)

    def test_one_atom_fits_a_limit_of_one(self):
        with patched_limit("MAX_ALPHABET_ATOMS", 1):
            self.assertEqual(atoms(RETRY_ONLY), RETRY_ONLY_ATOMS)
            self.assertEqual(atoms(EMPTY), EMPTY_ATOMS)

    def test_many_atoms_from_a_pattern_raise(self):
        # [a][b]...: 300 one-character states, so 301 atoms (each letter, plus the
        # rest), over the default 256.
        pattern = "".join("[\\u%04x]" % (0x100 + index) for index in range(300))
        automaton = from_pattern(pattern, "match")
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            atoms(automaton)
        self.assert_budget_error(
            caught.exception, "MAX_ALPHABET_ATOMS", limits.MAX_ALPHABET_ATOMS
        )

    def test_set_operations_are_charged(self):
        # Splitting ANY by [a-c] needs at least one intersection through
        # SetOperations, which costs one unit per interval of each operand: at least
        # 1 + 1 = 2, over a limit of 1. Exact totals depend on how the difference
        # A - L is formed, which section 5.4 does not fix, so none is pinned here.
        with patched_limit("MAX_CHARSET_WORK", 1):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                atoms(OVERLAP)
        self.assert_budget_error(caught.exception, "MAX_CHARSET_WORK", 1)

    def test_default_limits_suffice_for_the_hand_cases(self):
        for name, automaton, expected in HAND_CASES:
            with self.subTest(name):
                self.assertEqual(atoms(automaton), expected)


if __name__ == "__main__":
    unittest.main()
