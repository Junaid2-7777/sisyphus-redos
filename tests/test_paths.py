"""The path bound: ``paths.most_paths`` returns the most paths ``T`` has on any one
string, or ``None`` when some string has more than the cap (docs/05-architecture.md
section 5.4; open question T7 in docs/12-open-questions.md).

What this module checks:

- Exact maxima on hand-built automata: one path, a state listed twice in ``initial``
  (counts twice), labels that keep two branches apart, a diamond chain, cycles that
  keep the count bounded, an automaton with no states.
- Exact maxima on small patterns: an unambiguous pattern in match and search mode (the
  ``RETRY`` paths count), two equal one-character options and the same followed by
  ``b``, ``(a|a)b``, ``[a-c]+[b-d]``, ``(?:a?){4}b`` (a
  central binomial coefficient) and ``(?:a?){n}a{n}`` (``2**n``).
- The cap: a maximum equal to the cap is returned, one above it gives ``None``. The T7
  pattern ``(?:a?){30}a{30}`` gives ``None`` under ``MAX_LINEAR_PATHS``.
- The cost rule: expanding one count vector on one atom costs ``1 + sum over its states
  s of len(transitions[s])`` steps of ``MAX_SET_SEARCH_STEPS``. Exact totals for tiny
  automata, completing at the limit and raising ``state set search steps`` one under.

Where expected values come from:

- Every maximum is worked out by hand in the comment beside its case.
- ``brute_force_max`` is an independent oracle: it enumerates every string up to a
  length ``L`` over chosen sample characters and follows every path of ``T`` one by
  one (a list with one entry per path, not a count vector), so it shares neither code
  nor method with ``sisyphus.paths``. Each pattern case asserts that the oracle, run on
  the automaton ``build_automaton`` produced, agrees with the hand value, and the
  comment says why ``L`` and the sample characters reach the maximum.
- Step totals are counted by hand from the rule above; the comments list each vector
  and atom expanded.
- Nothing here was obtained by running ``sisyphus.paths``.
"""

from __future__ import annotations

import contextlib
import itertools
import unittest
from math import comb
from typing import Iterator, List, Optional, Sequence, Tuple
from unittest import mock

from sisyphus import limits, paths
from sisyphus.alphabet import atoms
from sisyphus.automaton import Automaton, State, Transition, build_automaton
from sisyphus.charset import CharSet
from sisyphus.errors import AnalysisBudgetExceeded, SisyphusError
from sisyphus.parser import parse
from sisyphus.paths import most_paths
from sisyphus.program import build_program

# A negated class that matches only "a". CPython never merges a negated class into a
# set or factors it against a literal (re._parser keeps BRANCH, IN NEGATE ..., OR,
# LITERAL a), so `(ONLY_A|a)` stays two options that read the same character, where
# `(a|a)` becomes `a(?:|)`.
ONLY_A = r"[^\x00-\x60\x62-\U0010ffff]"

ANY = CharSet.ANY
SET_A = CharSet.of("a")
SET_B = CharSet.of("b")
NOT_A = SET_A.negate()
# Hand-made atom partitions for hand-built automata whose labels use only a, or a and b.
ATOMS_A = (NOT_A, SET_A)
ATOMS_AB = (
    CharSet.of("ab").negate(),
    SET_A,
    SET_B,
)
# A finer partition than needed: still a valid set of atoms (every label contains or
# misses each part), so the maximum must not change.
ATOMS_A_FINE = (
    CharSet.range(0, ord("a") - 1),
    SET_A,
    CharSet.range(ord("a") + 1, 0x10FFFF),
)

LARGE_CAP = 1_000_000


def hand_built(
    state_sets: Sequence[CharSet],
    edges: Sequence[Tuple[int, CharSet, int]] = (),
    initial: Tuple[int, ...] = (0,),
    retry: Optional[int] = None,
) -> Automaton:
    """An ``Automaton`` from ``(source, label, target)`` edges in priority order.
    Accepts are empty: ``most_paths`` counts paths, and every state counts."""
    transitions: List[List[Transition]] = [[] for _ in state_sets]
    for source, label, target in edges:
        transitions[source].append(Transition(target, label))
    return Automaton(
        states=tuple(
            State(None if index == retry else index, charset, 1)
            for index, charset in enumerate(state_sets)
        ),
        transitions=tuple(tuple(found) for found in transitions),
        initial=initial,
        accepts=tuple(() for _ in state_sets),
        initial_accepts=(),
        retry=retry,
    )


def from_pattern(pattern: str, mode: str) -> Automaton:
    return build_automaton(build_program(parse(pattern), analysis=True), mode)


def brute_force_max(automaton: Automaton, samples: str, longest: int) -> Tuple[int, List[str]]:
    """The most paths of ``automaton`` on any string of at most ``longest`` characters
    from ``samples``, and every such string reaching it, shortest first. Each path is
    followed on its own: ``ends`` holds one entry per path, the state it is in."""
    best = -1
    reaching: List[str] = []
    for length in range(longest + 1):
        for letters in itertools.product(samples, repeat=length):
            ends = list(automaton.initial)
            for letter in letters:
                ends = [
                    transition.target
                    for state in ends
                    for transition in automaton.transitions[state]
                    if transition.label.contains(ord(letter))
                ]
            if len(ends) > best:
                best = len(ends)
                reaching = ["".join(letters)]
            elif len(ends) == best:
                reaching.append("".join(letters))
    return best, reaching


@contextlib.contextmanager
def patched_limit(name: str, value: int) -> Iterator[None]:
    """Set limit ``name`` to ``value`` in ``sisyphus.limits``, and in
    ``sisyphus.paths`` too if it imported the name."""
    with contextlib.ExitStack() as stack:
        for module in (limits, paths):
            if hasattr(module, name):
                stack.enter_context(mock.patch.object(module, name, value))
        yield


def labels_within(automaton: Automaton, allowed: CharSet) -> bool:
    """True when every state set and label of T lies inside ``allowed``, so a string
    with any other character has no path past it."""
    for state in automaton.states:
        if state.instruction is not None and not state.charset.intersect(
            allowed.negate()
        ).is_empty():
            return False
    for outgoing in automaton.transitions:
        for transition in outgoing:
            if not transition.label.intersect(allowed.negate()).is_empty():
                return False
    return True


def optional_then_mandatory(n: int) -> int:
    """Hand count of the most paths of ``(?:a?){n}a{n}`` in match mode.

    The analysis program writes both counted repeats out, so T has 2n states, all
    [a]: o1..on (the optional a's) and m1..mn, each a different CHAR, reached from any
    one source by at most one epsilon path, so no copies. A path of T on a^k is k + 1
    states: the k consumed and the one it then arrives at. Those k + 1 states are j of
    the o's, in order, then m1..m(k+1-j): any choice of j o's works, because every a?
    in between may be skipped, but the m's must start at m1 and be consecutive. So
    paths(a^k) = sum of C(n, j) over k + 1 - n <= j <= k + 1, a window of n + 1
    consecutive entries of row n. The whole row, 2**n, fits only at k = n - 1; every
    other k leaves out a non-zero entry. A string with any other character has no path
    past it. So the maximum is 2**n, reached on a^(n-1) only."""
    best = 0
    for k in range(2 * n):
        best = max(best, sum(comb(n, j) for j in range(max(0, k + 1 - n), min(n, k + 1) + 1)))
    return best


class TestFormula(unittest.TestCase):
    """The closed forms used below, checked against their derivations."""

    def test_optional_then_mandatory_is_a_power_of_two(self):
        for n in range(1, 12):
            with self.subTest(n=n):
                self.assertEqual(optional_then_mandatory(n), 2 ** n)


class TestHandBuilt(unittest.TestCase):
    def test_no_states_has_no_paths(self):
        # SPEC: an automaton with an empty initial tuple (T of `$` in match mode) has
        # the zero vector for the empty string and none other, so the most paths on
        # any string is 0. Section 5.4 searches "non-zero vectors"; this reads the
        # result for none as 0, not None.
        automaton = hand_built([], initial=())
        self.assertEqual(most_paths(automaton, (ANY,), LARGE_CAP), 0)

    def test_one_state_one_path(self):
        # initial (0,): the empty string has 1 path; after any character, none.
        automaton = hand_built([SET_A])
        self.assertEqual(most_paths(automaton, ATOMS_A, LARGE_CAP), 1)

    def test_state_listed_twice_in_initial_counts_twice(self):
        # Section 5.4: "a state listed twice counts twice". The empty string has 2
        # paths (3 for three entries); every non-empty string has none.
        for initial, expected in (((0, 0), 2), ((0, 0, 0), 3)):
            with self.subTest(initial=initial):
                automaton = hand_built([SET_A], initial=initial)
                self.assertEqual(most_paths(automaton, ATOMS_A, LARGE_CAP), expected)

    def test_duplicate_initial_entries_flow_through_transitions(self):
        # initial (0, 0), 0 -> 1 on [a]: on "a" the vector is {1: 2}, sum 2.
        # Then 1 -> 2 and 1 -> 3 on [a]: on "aa" {2: 2, 3: 2}, sum 4, the maximum.
        automaton = hand_built(
            [SET_A, SET_A, SET_A, SET_A],
            edges=[(0, SET_A, 1), (1, SET_A, 2), (1, SET_A, 3)],
            initial=(0, 0),
        )
        self.assertEqual(brute_force_max(automaton, "az", 3)[0], 4)
        self.assertEqual(most_paths(automaton, ATOMS_A, LARGE_CAP), 4)

    def test_branches_on_different_labels_never_add_up(self):
        # 0 -> 1 on [a], 0 -> 2 on [b]. One string reads one character at a time, so
        # after one character only one branch is alive: the maximum is 1. A search
        # that took every label at once would say 2.
        automaton = hand_built(
            [CharSet.of("ab"), SET_A, SET_B], edges=[(0, SET_A, 1), (0, SET_B, 2)]
        )
        self.assertEqual(brute_force_max(automaton, "abz", 2)[0], 1)
        self.assertEqual(most_paths(automaton, ATOMS_AB, LARGE_CAP), 1)

    def test_diamond_chain(self):
        # 0 -> 1, 0 -> 2, 1 -> 3, 2 -> 3, 3 -> 4, 3 -> 5, 4 -> 6, 5 -> 6, all on [a].
        # Sums: "" 1, a 2 ({1,2}), aa 2 ({3: 2}), aaa 4 ({4: 2, 5: 2}), aaaa 4
        # ({6: 4}), then 0. Maximum 4.
        edges = [
            (0, SET_A, 1), (0, SET_A, 2), (1, SET_A, 3), (2, SET_A, 3),
            (3, SET_A, 4), (3, SET_A, 5), (4, SET_A, 6), (5, SET_A, 6),
        ]
        automaton = hand_built([SET_A] * 7, edges=edges)
        self.assertEqual(brute_force_max(automaton, "az", 6)[0], 4)
        self.assertEqual(most_paths(automaton, ATOMS_A, LARGE_CAP), 4)

    def test_finer_atoms_give_the_same_maximum(self):
        # The diamond again, with "not a" cut in two: characters in one part are
        # still interchangeable, so the maximum stays 4.
        edges = [
            (0, SET_A, 1), (0, SET_A, 2), (1, SET_A, 3), (2, SET_A, 3),
            (3, SET_A, 4), (3, SET_A, 5), (4, SET_A, 6), (5, SET_A, 6),
        ]
        automaton = hand_built([SET_A] * 7, edges=edges)
        self.assertEqual(most_paths(automaton, ATOMS_A_FINE, LARGE_CAP), 4)

    def test_unambiguous_self_loop(self):
        # 0 -> 0 on [a]: one path on every a^k; the search must stop although the
        # automaton has a cycle (the vector {0: 1} repeats).
        automaton = hand_built([SET_A], edges=[(0, SET_A, 0)])
        self.assertEqual(most_paths(automaton, ATOMS_A, LARGE_CAP), 1)

    def test_finitely_ambiguous_cycle(self):
        # 0 -> 0 and 0 -> 1 on [a]; 1 has no edge. "" 1, then on every a^k (k >= 1)
        # {0: 1, 1: 1}, sum 2. Bounded although 0 is on a cycle. Maximum 2.
        automaton = hand_built([SET_A, SET_A], edges=[(0, SET_A, 0), (0, SET_A, 1)])
        self.assertEqual(brute_force_max(automaton, "az", 4)[0], 2)
        self.assertEqual(most_paths(automaton, ATOMS_A, LARGE_CAP), 2)

    def test_retry_state_paths_count(self):
        # A hand-built search-mode shape: state 0 [a] (no edges), RETRY 1 with
        # 1 -> 0 and 1 -> 1 on ANY; initial (0, 1). "" 2; after any character
        # {0: 1, 1: 1}, sum 2. RETRY's own path is counted: without it the answer
        # would be 1.
        automaton = hand_built(
            [SET_A, ANY], edges=[(1, ANY, 0), (1, ANY, 1)], initial=(0, 1), retry=1
        )
        self.assertEqual(brute_force_max(automaton, "az", 3)[0], 2)
        self.assertEqual(most_paths(automaton, ATOMS_A, LARGE_CAP), 2)


class TestPatterns(unittest.TestCase):
    def check(self, pattern: str, mode: str, samples: str, longest: int, expected: int,
              reaching: Optional[List[str]] = None) -> Automaton:
        automaton = from_pattern(pattern, mode)
        best, found = brute_force_max(automaton, samples, longest)
        self.assertEqual(best, expected, "the hand count disagrees with the oracle")
        if reaching is not None:
            self.assertEqual(found, reaching)
        self.assertEqual(most_paths(automaton, atoms(automaton), LARGE_CAP), expected)
        return automaton

    def test_unambiguous_in_match_mode(self):
        # `ab` match: states a and b, a -> b on [a]. "" 1 (at a), "a" 1 (at b), then
        # none: b only leads to MATCH. Maximum 1. T is acyclic with 2 states, so no
        # string of 2 or more characters has a path: L = 2 covers every case.
        self.check("ab", "match", "abz", 2, 1, ["", "a"])

    def test_unambiguous_in_search_mode(self):
        # `ab` search: a, RETRY, b. initial (a, RETRY). RETRY -> a and RETRY -> RETRY
        # on ANY; a -> b on [a]; b has no edge. Only RETRY's self loop reaches RETRY
        # and only RETRY or the start reaches a, so after any string RETRY has 1 path
        # and a has 1; b has 1 exactly when the last character is a. "" gives 2,
        # any string ending in a gives 3. Maximum 3. The vector depends only on the
        # last character, so L = 3 is more than enough.
        automaton = self.check("ab", "search", "abz", 3, 3)
        self.assertIsNotNone(automaton.retry)

    def test_two_equal_branches(self):
        # `(ONLY_A|a)` match: two CHAR [a] instructions, two states, both in initial,
        # both leading only to MATCH. "" has 2 paths, any other string none.
        # Maximum 2.
        self.check("(%s|a)" % ONLY_A, "match", "az", 2, 2, [""])

    def test_two_equal_branches_rejoin(self):
        # `(ONLY_A|a)b` match: both [a] states go to the one b state on [a] (one
        # arrival per source, so one copy). "" 2, "a" 2 ({b: 2}), then none.
        # Maximum 2. Acyclic with 3 states: L = 3.
        self.check("(%s|a)b" % ONLY_A, "match", "abz", 3, 2, ["", "a"])

    def test_factored_equal_branches_rejoin(self):
        # `(a|a)b` match: CPython factors the a out (re._parser dump: SUBPATTERN 1,
        # LITERAL a, BRANCH, OR; then LITERAL b), leaving two empty options. One a
        # state in initial: "" 1. After "a" both empty options arrive at b: {b: 2}.
        # Then none. Maximum 2, on "a" only. Acyclic with 2 states: L = 3 is enough.
        self.check("(a|a)b", "match", "abz", 3, 2, ["a"])

    def test_loop_into_overlapping_class(self):
        # `[a-c]+[b-d]` match: s0 [a-c] -> s0 and -> s1 [b-d], both on [a-c]; s1 has
        # no edge. Every non-empty string in [a-c]* gives {s0: 1, s1: 1}, sum 2; any
        # other non-empty string gives 0. The vector depends only on whether every
        # character is in [a-c], so L = 2 suffices.
        self.check("[a-c]+[b-d]", "match", "abdz", 2, 2)

    def test_central_binomial(self):
        # `(?:a?){4}b` match: states o1..o4 (all [a]) and b. A path on a^k is k
        # consumed o's in order, then an arrival at a later o or at b:
        # C(4, k + 1) + C(4, k) = C(5, k + 1). Maximum C(5, 2) = C(5, 3) = 10, on
        # "a" and "aa". A b ends every path (b only leads to MATCH), and other
        # characters kill them, so only a^k matter; T is acyclic with 5 states, so
        # L = 4 covers them.
        automaton = self.check("(?:a?){4}b", "match", "ab", 4, comb(5, 2), ["a", "aa"])
        self.assertEqual(len(automaton.states), 5)

    def test_optional_then_mandatory_small(self):
        # `(?:a?){n}a{n}` match, see optional_then_mandatory: 2**n on a^(n-1) only.
        # Every set of T is [a] (asserted), so only a^k matter; T is acyclic with 2n
        # states, so L = 2n - 1 covers every a^k with a path.
        for n in (1, 2, 3, 4, 6):
            with self.subTest(n=n):
                pattern = "(?:a?){%d}a{%d}" % (n, n)
                automaton = from_pattern(pattern, "match")
                self.assertEqual(len(automaton.states), 2 * n)
                self.assertTrue(labels_within(automaton, SET_A))
                best, reaching = brute_force_max(automaton, "a", 2 * n - 1)
                self.assertEqual(best, optional_then_mandatory(n))
                self.assertEqual(reaching, ["a" * (n - 1)])
                self.assertEqual(
                    most_paths(automaton, atoms(automaton), LARGE_CAP), 2 ** n
                )


class TestCap(unittest.TestCase):
    def test_maximum_equal_to_cap_is_returned(self):
        # Maxima from the hand counts above.
        cases = (
            (hand_built([SET_A], initial=(0, 0)), ATOMS_A, 2),
            (from_pattern("(?:a?){4}b", "match"), None, 10),
            (from_pattern("(?:a?){3}a{3}", "match"), None, 8),
        )
        for automaton, alphabet, maximum in cases:
            found_atoms = alphabet if alphabet is not None else atoms(automaton)
            with self.subTest(maximum=maximum):
                self.assertEqual(most_paths(automaton, found_atoms, maximum), maximum)
                self.assertIsNone(most_paths(automaton, found_atoms, maximum - 1))

    def test_linear_paths_limit_on_both_sides(self):
        # 2**6 = 64 is within MAX_LINEAR_PATHS (100); 2**7 = 128 is over it.
        self.assertEqual(limits.MAX_LINEAR_PATHS, 100)
        six = from_pattern("(?:a?){6}a{6}", "match")
        seven = from_pattern("(?:a?){7}a{7}", "match")
        self.assertEqual(most_paths(six, atoms(six), limits.MAX_LINEAR_PATHS), 64)
        self.assertIsNone(most_paths(seven, atoms(seven), limits.MAX_LINEAR_PATHS))

    def test_t7_pattern_is_over_the_cap(self):
        # T7 (docs/12-open-questions.md): finitely ambiguous, but 2**30 paths on
        # a^29 by optional_then_mandatory.
        automaton = from_pattern("(?:a?){30}a{30}", "match")
        self.assertIsNone(most_paths(automaton, atoms(automaton), limits.MAX_LINEAR_PATHS))

    def test_unbounded_paths_never_give_a_number(self):
        # SPEC: most_paths is specified for finitely ambiguous T. On `(a|a)*` (EDA:
        # 2**k paths on a^k) and `a*a*` (IDA: k + 2 paths on a^k) some string has
        # more than any cap, so a number would be wrong. Section 5.4 says None "if
        # some string has more than cap"; an implementation that relies on the
        # precondition may instead run out of search steps. Either is accepted, a
        # number is not.
        for pattern in ("(a|a)*", "a*a*"):
            with self.subTest(pattern=pattern):
                automaton = from_pattern(pattern, "match")
                with patched_limit("MAX_SET_SEARCH_STEPS", 100_000):
                    try:
                        result = most_paths(automaton, atoms(automaton), 100)
                    except AnalysisBudgetExceeded:
                        continue
                self.assertIsNone(result)


class TestSearchSteps(unittest.TestCase):
    """Costs from the rule of section 5.4: each distinct non-zero vector reached is
    expanded on every atom, at 1 + sum over its states s of len(transitions[s]).

    SPEC: "its states" is read as the states with a non-zero entry in the vector, and
    the cost is charged for every expansion, including one that gives the zero
    vector or a vector already seen."""

    def assert_budget_error(self, err: AnalysisBudgetExceeded, maximum: int) -> None:
        self.assertIsInstance(err, SisyphusError)
        self.assertEqual(err.limit, "state set search steps")
        self.assertEqual(err.limit, limits.LIMIT_NAMES["MAX_SET_SEARCH_STEPS"])
        self.assertEqual(err.maximum, maximum)
        self.assertGreater(err.value, maximum)

    def assert_cost(self, automaton: Automaton, alphabet: Tuple[CharSet, ...],
                    total: int, expected: int) -> None:
        with patched_limit("MAX_SET_SEARCH_STEPS", total):
            self.assertEqual(most_paths(automaton, alphabet, LARGE_CAP), expected)
        with patched_limit("MAX_SET_SEARCH_STEPS", total - 1):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                most_paths(automaton, alphabet, LARGE_CAP)
        self.assert_budget_error(caught.exception, total - 1)

    def test_two_states_in_a_line(self):
        # 0 -> 1 on [a]; atoms (not a, a). Vectors: v0 = {0: 1}, v1 = {1: 1}.
        #   v0 on not-a: 1 + len(transitions[0]) = 2 (gives zero)
        #   v0 on a:     2 (gives v1)
        #   v1 on not-a: 1 + 0 = 1;  v1 on a: 1 (both give zero)
        # Total 6. Maximum 1.
        automaton = hand_built([SET_A, SET_A], edges=[(0, SET_A, 1)])
        self.assert_cost(automaton, ATOMS_A, 6, 1)

    def test_cost_is_per_state_not_per_path(self):
        # The same automaton with initial (0, 0): v0 = {0: 2}, v1 = {1: 2}. The same
        # states, so the same total, 6. Maximum 2.
        automaton = hand_built([SET_A, SET_A], edges=[(0, SET_A, 1)], initial=(0, 0))
        self.assert_cost(automaton, ATOMS_A, 6, 2)

    def test_a_repeated_vector_is_expanded_once(self):
        # 0 -> 0 on [a]. v0 = {0: 1}; on a it gives v0 again, on not-a zero.
        # 2 atoms * (1 + 1) = 4. Maximum 1.
        automaton = hand_built([SET_A], edges=[(0, SET_A, 0)])
        self.assert_cost(automaton, ATOMS_A, 4, 1)

    def test_cost_counts_every_atom(self):
        # 0 -> 1 on [a] with the three atoms of ATOMS_A_FINE: v0 costs 3 * 2 = 6,
        # v1 costs 3 * 1 = 3. Total 9. Maximum 1.
        automaton = hand_built([SET_A, SET_A], edges=[(0, SET_A, 1)])
        self.assert_cost(automaton, ATOMS_A_FINE, 9, 1)

    def test_two_states_in_one_vector(self):
        # 0 -> 0 and 0 -> 1 on [a]; 1 has no edge. Atoms (not a, a).
        #   v0 = {0: 1}:       2 atoms * (1 + 2) = 6; on a gives v1 = {0: 1, 1: 1}
        #   v1 = {0: 1, 1: 1}: 2 atoms * (1 + 2 + 0) = 6; on a gives v1 again
        # Total 12. Maximum 2.
        automaton = hand_built([SET_A, SET_A], edges=[(0, SET_A, 0), (0, SET_A, 1)])
        self.assert_cost(automaton, ATOMS_A, 12, 2)


if __name__ == "__main__":
    unittest.main()
