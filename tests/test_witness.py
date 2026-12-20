"""Candidate attack strings: ``witness.candidates(automaton, ambiguity, atoms)`` turns
each ambiguity finding into ``Candidate`` values (``prefix``, ``pump``, ``suffix``,
``finding``, ``total_failure``) as docs/05-architecture.md section 5.4 specifies, and
docs/04-theory.md section 8 explains.

What this module proves:

- The pump has one character per entry of the finding's ``labels``, each
  ``chr(label.sample())``, and that word really labels the finding's paths: both cycles
  of an EDA finding, all three paths of an IDA finding. Checked by walking the paths
  through ``automaton.transitions`` here, not by trusting the finding.
- The prefix takes some path of ``T`` from an entry of ``automaton.initial`` to the
  pivot (``state`` for EDA, ``p`` for IDA), by a set simulation written here.
- A candidate marked ``total_failure`` really fails: the reference matcher finds no
  match on ``prefix + pump * n + suffix`` for n = 1..6, and CPython's ``re`` agrees.
  Run over the EDA and IDA patterns of the textbook corpus (docs/06-test-plan.md
  section 6.3) in search mode.
- Exact candidates worked out by hand from the spec for ``(a+)+$`` in match and search
  mode.
- Unanchored ``(a+)+`` has no total-failure suffix, so its only candidate is the
  fallback with the empty suffix. A hand-built automaton shows the fallback search
  restricted to the pumped states finding a non-empty suffix before the empty one.
- Ordering: stable sort of the findings by pump length; duplicates dropped; at most
  ``MAX_CANDIDATES`` kept.
- The prefix search avoids accepts-anywhere states and falls back to the unrestricted
  search (open question T13).
- ``MAX_SET_SEARCH_STEPS``: a hand-costed case passes at its exact cost and raises
  ``AnalysisBudgetExceeded`` named ``state set search steps`` one step below.
- Two calls give equal results.

Where expected values come from:

- Exact candidates and step costs are derived by hand from docs/05-architecture.md
  section 5.4; the comment above each test shows the working.
- Failure of attack strings comes from ``sisyphus.matcher.run`` on the exact program
  (independent of the analysis, see AGENTS.md) and from CPython's ``re``.
- Which textbook patterns can have a total-failure candidate is argued by hand in
  ``TOTAL_FAILURE_EXISTS`` and ``NEVER_TOTAL_FAILURE`` below, and the second set is
  confirmed with CPython ``re.search`` on every candidate string.
- The atoms passed in are computed here by ``partition_atoms``, an independent reading
  of the refinement in section 5.4, so these tests do not depend on ``alphabet.py``.
- ``ambiguity.analyse`` and ``automaton.build_automaton`` are existing, separately
  tested code; they supply the inputs, never the expected outputs.
"""

from __future__ import annotations

import re
import unittest
from typing import Iterable, List, Sequence, Set, Tuple
from unittest import mock

from sisyphus import limits
from sisyphus.ambiguity import Ambiguity, EdaFinding, IdaFinding, analyse
from sisyphus.automaton import Accept, Automaton, State, Transition, build_automaton
from sisyphus.charset import CharSet
from sisyphus.errors import AnalysisBudgetExceeded
from sisyphus.matcher import run
from sisyphus.parser import parse
from sisyphus.program import build_program
from sisyphus.witness import Candidate, blocked_candidates, candidates

A = CharSet.of("a")
B = CharSet.of("b")
C = CharSet.of("c")
AB = CharSet.of("ab")
Z = CharSet.of("z")
ANY = CharSet.ANY

MATCHER_BUDGET = 10 ** 7
PUMP_COUNTS = range(1, 7)

# Textbook entries of docs/06-test-plan.md section 6.3 whose T has EDA or IDA, search
# mode. Each is split by whether some string prefix + pump^n + suffix fails for every
# n, argued by hand:
#
# TOTAL_FAILURE_EXISTS: the pump's letters alone never complete a match, and a suffix
# character outside every label (or no suffix) leaves nothing to accept.
#   (a+)+$       "aa"*n + "b": no $ after the a's.
#   (a|aa)+$     "aaa"*n + "b": same.
#   ^(\w+\s?)*$  "aa"*n + "!": "^" holds only at 0, "!" is neither \w nor \s.
#   (?:x+x+)+y   "xx"*n: no "y".
#   (\d+)*\.     "00"*n: no ".".
#   (a+)+b|a*c   "aa"*n: neither "b" nor "c".
#   \s+$         " "*n + "a": "a" ends every run of spaces before the end.
#   .*.*=.*      "a"*n: no "=" (the findings whose pump is "a").
# T is exact for these strings: "$" is over-approximated only by accepting before a
# newline (docs/04-theory.md section 7), and none of the suffixes above has one.
TOTAL_FAILURE_EXISTS = (
    r"(a+)+$",
    r"(a|aa)+$",
    r"^(\w+\s?)*$",
    r"(?:x+x+)+y",
    r"(\d+)*\.",
    r"(a+)+b|a*c",
    r"\s+$",
    r".*.*=.*",
)

# NEVER_TOTAL_FAILURE: the pattern matches the empty string at the end of any text, so
# re.search succeeds on every string and no suffix can make it fail. The search-mode
# blow-up comes from the earlier start positions, which is the fallback's job.
NEVER_TOTAL_FAILURE = (
    r"(a|a)*$",
    r"(a*)*$",
    r"(x(a*)*)*$",
    r"(a|b|ab)*$",
)

RE_FUNCTIONS = {"search": re.search, "match": re.match, "fullmatch": re.fullmatch}


# ---------------------------------------------------------------------------------
# Independent helpers.


def partition_atoms(automaton: Automaton) -> Tuple[CharSet, ...]:
    """The atoms of docs/05-architecture.md section 5.4, computed here: refine ``ANY``
    by every set of T, sorted by smallest code point. The final partition does not
    depend on the order the sets are taken in, since two characters end in the same
    atom exactly when every set contains both or neither."""
    # SPEC: section 5.4 lists the sets of states, transitions and accepts; it does not
    # say whether the next_chars of initial_accepts count. Including them only splits
    # atoms further, which keeps every atom interchangeable everywhere in T.
    sets: List[CharSet] = [state.charset for state in automaton.states]
    for row in automaton.transitions:
        sets.extend(transition.label for transition in row)
    for row in tuple(automaton.accepts) + (automaton.initial_accepts,):
        for accept in row:
            if accept.label is not None:
                sets.append(accept.label)
            sets.append(accept.next_chars)
    atoms = [ANY]
    for charset in sets:
        refined = []
        for atom in atoms:
            for part in (atom.intersect(charset), atom.subtract(charset)):
                if not part.is_empty():
                    refined.append(part)
        atoms = refined
    return tuple(sorted(atoms, key=lambda atom: atom.intervals[0][0]))


def has_step(automaton: Automaton, source: int, target: int, char: str) -> bool:
    return any(
        transition.target == target and transition.label.contains(ord(char))
        for transition in automaton.transitions[source]
    )


def labels_path(automaton: Automaton, path: Sequence[int], word: str) -> bool:
    """Whether ``path`` (states, one more than ``word``) is a path of T reading
    ``word``."""
    if len(path) != len(word) + 1:
        return False
    return all(
        has_step(automaton, path[i], path[i + 1], word[i]) for i in range(len(word))
    )


def states_after(automaton: Automaton, text: str) -> Set[int]:
    current = set(automaton.initial)
    for char in text:
        current = {
            transition.target
            for state in current
            for transition in automaton.transitions[state]
            if transition.label.contains(ord(char))
        }
    return current


def pivot_of(finding) -> int:
    return finding.state if isinstance(finding, EdaFinding) else finding.p


def findings_of(ambiguity: Ambiguity) -> tuple:
    return ambiguity.eda if ambiguity.kind == "exponential" else ambiguity.ida


def pipeline(pattern: str, mode: str):
    automaton = build_automaton(build_program(parse(pattern), analysis=True), mode)
    ambiguity = analyse(automaton)
    return automaton, ambiguity, partition_atoms(automaton)


def triples(found: Iterable[Candidate]) -> List[Tuple[str, str, str, bool]]:
    return [(c.prefix, c.pump, c.suffix, c.total_failure) for c in found]


def everything(found: Iterable[Candidate]) -> list:
    return [(c.prefix, c.pump, c.suffix, c.finding, c.total_failure) for c in found]


def attack(candidate: Candidate, n: int) -> str:
    return candidate.prefix + candidate.pump * n + candidate.suffix


def eda_gadgets() -> Automaton:
    """Three disjoint EDA loops, each state initial, no accepts anywhere:

        0 -a-> 0, 0 -a-> 1, 1 -a-> 0          cycles of length 2 on "aa"
        2 -b-> 2, 2 -b-> 3, 3 -b-> 4, 4 -b-> 2 cycles of length 3 on "bbb"
        5 -c-> 5, 5 -c-> 6, 6 -c-> 5          cycles of length 2 on "cc"
    """
    return Automaton(
        states=(
            State(0, A, 1),
            State(0, A, 2),
            State(1, B, 1),
            State(1, B, 2),
            State(1, B, 3),
            State(2, C, 1),
            State(2, C, 2),
        ),
        transitions=(
            (Transition(0, A), Transition(1, A)),
            (Transition(0, A),),
            (Transition(2, B), Transition(3, B)),
            (Transition(4, B),),
            (Transition(2, B),),
            (Transition(5, C), Transition(6, C)),
            (Transition(5, C),),
        ),
        initial=(0, 2, 5),
        accepts=((), (), (), (), (), (), ()),
        initial_accepts=(),
        retry=None,
    )


FINDING_A = EdaFinding(0, (0, 0, 0), (0, 1, 0), (A, A))
# The same two cycles named the other way round: a different finding, same strings.
FINDING_A_SWAPPED = EdaFinding(0, (0, 1, 0), (0, 0, 0), (A, A))
FINDING_B = EdaFinding(2, (2, 2, 2, 2), (2, 3, 4, 2), (B, B, B))
FINDING_C = EdaFinding(5, (5, 5, 5), (5, 6, 5), (C, C))


def exponential(*findings: EdaFinding) -> Ambiguity:
    return Ambiguity("exponential", None, tuple(findings), (), ())


# ---------------------------------------------------------------------------------


class TestAtomsHelper(unittest.TestCase):
    """The helper that supplies atoms is itself checked against a hand partition."""

    def test_dollar_loop_atoms(self) -> None:
        # (a+)+$ in match mode: its sets are [a] (states, transitions, accept labels)
        # and [\n] (the accept's next_chars, from "$"). The atoms are everything else
        # (smallest code point 0), [\n] (10) and [a] (97), in that order.
        automaton, _, atoms = pipeline(r"(a+)+$", "match")
        self.assertEqual(atoms, (ANY.subtract(CharSet.of("a\n")), CharSet.of("\n"), A))


class TestCandidateProperties(unittest.TestCase):
    """Pump, prefix and total failure checked on every textbook EDA and IDA entry."""

    def test_every_textbook_pattern_has_a_finding(self) -> None:
        # Guards the loop below against passing vacuously.
        for pattern in TOTAL_FAILURE_EXISTS + NEVER_TOTAL_FAILURE:
            with self.subTest(pattern=pattern):
                _, ambiguity, _ = pipeline(pattern, "search")
                self.assertIn(ambiguity.kind, ("exponential", "polynomial"))
                self.assertTrue(findings_of(ambiguity))

    def test_pump_is_the_sample_of_each_label_and_labels_the_finding(self) -> None:
        for pattern in TOTAL_FAILURE_EXISTS + NEVER_TOTAL_FAILURE:
            automaton, ambiguity, atoms = pipeline(pattern, "search")
            found = candidates(automaton, ambiguity, atoms)
            self.assertTrue(found, pattern)
            for candidate in found:
                with self.subTest(pattern=pattern, candidate=candidate):
                    finding = candidate.finding
                    self.assertIn(finding, findings_of(ambiguity))
                    self.assertEqual(
                        candidate.pump,
                        "".join(chr(label.sample()) for label in finding.labels),
                    )
                    for char, label in zip(candidate.pump, finding.labels):
                        self.assertTrue(label.contains(ord(char)))
                    if isinstance(finding, EdaFinding):
                        paths = (finding.cycle_a, finding.cycle_b)
                        self.assertNotEqual(finding.cycle_a, finding.cycle_b)
                    else:
                        paths = (finding.path_p, finding.path_pq, finding.path_q)
                    for path in paths:
                        self.assertTrue(labels_path(automaton, path, candidate.pump))

    def test_prefix_reaches_the_pivot(self) -> None:
        for pattern in TOTAL_FAILURE_EXISTS + NEVER_TOTAL_FAILURE:
            automaton, ambiguity, atoms = pipeline(pattern, "search")
            for candidate in candidates(automaton, ambiguity, atoms):
                with self.subTest(pattern=pattern, candidate=candidate):
                    pivot = pivot_of(candidate.finding)
                    self.assertIn(pivot, states_after(automaton, candidate.prefix))
                    if pivot in automaton.initial:
                        self.assertEqual(candidate.prefix, "")

    def test_total_failure_candidates_fail_on_matcher_and_re(self) -> None:
        checked = 0
        for pattern in TOTAL_FAILURE_EXISTS + NEVER_TOTAL_FAILURE:
            automaton, ambiguity, atoms = pipeline(pattern, "search")
            program = build_program(parse(pattern))
            for candidate in candidates(automaton, ambiguity, atoms):
                if not candidate.total_failure:
                    continue
                checked += 1
                for n in PUMP_COUNTS:
                    text = attack(candidate, n)
                    with self.subTest(pattern=pattern, text=text):
                        result = run(program, text, "search", budget=MATCHER_BUDGET)
                        self.assertIsNone(result.match)
                        self.assertIsNone(re.search(pattern, text))
        self.assertGreaterEqual(checked, len(TOTAL_FAILURE_EXISTS))

    def test_total_failure_found_where_a_failing_string_exists(self) -> None:
        # Hand argument for each pattern above TOTAL_FAILURE_EXISTS.
        for pattern in TOTAL_FAILURE_EXISTS:
            with self.subTest(pattern=pattern):
                found = candidates(*pipeline(pattern, "search"))
                self.assertTrue(any(c.total_failure for c in found))

    def test_no_total_failure_where_search_always_matches(self) -> None:
        for pattern in NEVER_TOTAL_FAILURE:
            found = candidates(*pipeline(pattern, "search"))
            self.assertTrue(found, pattern)
            for candidate in found:
                with self.subTest(pattern=pattern, candidate=candidate):
                    self.assertFalse(candidate.total_failure)
                    # CPython confirms no suffix could fail here: the attack string
                    # itself matches.
                    for n in (1, 2, 3):
                        self.assertIsNotNone(re.search(pattern, attack(candidate, n)))

    def test_findings_follow_ambiguity_order_stably_sorted_by_pump_length(self) -> None:
        for pattern in TOTAL_FAILURE_EXISTS + NEVER_TOTAL_FAILURE:
            automaton, ambiguity, atoms = pipeline(pattern, "search")
            source = findings_of(ambiguity)
            keys = []
            for candidate in candidates(automaton, ambiguity, atoms):
                index = source.index(candidate.finding)
                keys.append((len(candidate.finding.labels), index))
            with self.subTest(pattern=pattern):
                self.assertEqual(keys, sorted(keys))

    def test_no_two_candidates_share_prefix_pump_and_suffix(self) -> None:
        for pattern in TOTAL_FAILURE_EXISTS + NEVER_TOTAL_FAILURE:
            found = candidates(*pipeline(pattern, "search"))
            strings = [(c.prefix, c.pump, c.suffix) for c in found]
            with self.subTest(pattern=pattern):
                self.assertEqual(len(strings), len(set(strings)))
                self.assertLessEqual(len(found), limits.MAX_CANDIDATES)

    def test_polynomial_candidates_come_from_ida_findings(self) -> None:
        # .*.*=.* is polynomial (docs/06-test-plan.md section 6.3), so its candidates
        # come from the IDA findings.
        automaton, ambiguity, atoms = pipeline(r".*.*=.*", "search")
        self.assertEqual(ambiguity.kind, "polynomial")
        for candidate in candidates(automaton, ambiguity, atoms):
            self.assertIsInstance(candidate.finding, IdaFinding)


class TestExactCandidates(unittest.TestCase):
    def test_dollar_loop_in_match_mode(self) -> None:
        # (a+)+$, match mode. T (from build_automaton) has states 0 and 1, both [a],
        # each with transitions to 0 and 1 on [a] and one accept ([a], [\n], at_end).
        # initial = (0,). The finding is analyse's single EDA finding; its labels are
        # ([a], [a]), so the pump is "aa".
        # Prefix: the pivot 0 is in initial, so "".
        # Pumped configuration: start ({0}, {}, False).
        #   "a" -> ({0, 1}, [\n], True)   (accept of 0 fires on "a" being read)
        #   "a" -> ({0, 1}, [\n], True)   = C1, after one pump
        #   a second pump gives C1 again, so the cycle is {C1}: ({0,1}, [\n], True).
        # Suffix: the flag is true, so "" does not qualify. Atoms in order (see
        # TestAtomsHelper): rest (sample "b", the lowest a-z member), [\n], [a].
        #   "b": not in [\n], so it fires nothing; no transition reads "b", so the
        #   next configuration is ({}, {}, False) and ending there fires nothing.
        # So the suffix is "b" and the candidate is total failure.
        automaton, ambiguity, atoms = pipeline(r"(a+)+$", "match")
        self.assertEqual(len(ambiguity.eda), 1)
        found = candidates(automaton, ambiguity, atoms)
        self.assertEqual(triples(found), [("", "aa", "b", True)])
        self.assertIs(found[0].finding, ambiguity.eda[0])
        program = build_program(parse(r"(a+)+$"))
        for n in PUMP_COUNTS:
            text = "aa" * n + "b"
            self.assertIsNone(run(program, text, "match", budget=MATCHER_BUDGET).match)
            self.assertIsNone(re.match(r"(a+)+$", text))

    def test_dollar_loop_in_search_mode(self) -> None:
        # (a+)+$, search mode. T: 0 [a] -> 0, 2; 1 RETRY (ANY) -> 0, 1; 2 [a] -> 0, 2.
        # Accepts of 0 and 2: ([a], [\n], at_end); RETRY has none. initial = (0, 1).
        # The EDA finding is at state 0 with labels ([a], [a]): pump "aa", prefix "".
        # Pumped: start ({0,1}, {}, F); "a" -> ({0,1,2}, [\n], T); "a" -> the same,
        # and a second pump repeats it: pumped ({0,1,2}, [\n], T).
        # Suffix over atoms rest ("b"), [\n], [a]: "b" fires nothing (not in [\n]);
        # only RETRY reads it, giving ({0,1}, {}, F), whose flag is false. So "b".
        automaton, ambiguity, atoms = pipeline(r"(a+)+$", "search")
        self.assertEqual(atoms, (ANY.subtract(CharSet.of("a\n")), CharSet.of("\n"), A))
        found = candidates(automaton, ambiguity, atoms)
        self.assertEqual(triples(found), [("", "aa", "b", True)])
        self.assertIs(found[0].finding, ambiguity.eda[0])


class TestFallback(unittest.TestCase):
    def test_unanchored_loop_has_only_the_empty_fallback(self) -> None:
        # (a+)+, search mode. T: 0 [a] -> 0, 2; 1 RETRY -> 0, 1; 2 [a] -> 0, 2, and the
        # accepts of 0 and 2 are ([a], ANY, at_end): after an "a" the match succeeds
        # whatever follows. Pump "aa", prefix "" (0 is initial).
        # Pumped: ({0,1,2}, ANY, True). The flag rules out "", and every character is
        # in ANY, so no total-failure suffix exists.
        # Fallback restricted to the pumped states {0, 2}: their own accepts give
        # (ANY, True) again, so nothing qualifies there either. Then the empty suffix.
        # The restricted search is the total-failure search with only the pumped
        # states and their accepts, so it finds nothing here either. Section 5.4 then
        # adds one one-character suffix per atom, in atom order, and the empty suffix.
        # Atoms (sets [a] and ANY): the rest (smallest code point 0) then [a]; their
        # samples are taken from the atoms here, not assumed.
        automaton, ambiguity, atoms = pipeline(r"(a+)+", "search")
        found = candidates(automaton, ambiguity, atoms)
        expected = [("", "aa", chr(atom.sample()), False) for atom in atoms]
        expected.append(("", "aa", "", False))
        self.assertEqual(len(atoms), 2)
        self.assertEqual(triples(found), expected)
        self.assertIs(found[0].finding, ambiguity.eda[0])

    def test_unanchored_loop_fallbacks_end_with_the_empty_suffix(self) -> None:
        # Holds under any reading of the restricted search: no candidate claims total
        # failure, and the empty suffix comes last ("then the empty suffix").
        automaton, ambiguity, atoms = pipeline(r"(a+)+", "search")
        found = candidates(automaton, ambiguity, atoms)
        self.assertTrue(found)
        self.assertFalse(any(c.total_failure for c in found))
        last = found[-1]
        self.assertEqual((last.prefix, last.pump, last.suffix), ("", "aa", ""))
        # CPython: every such string matches, so total failure was impossible.
        for candidate in found:
            for n in PUMP_COUNTS:
                self.assertIsNotNone(re.search(r"(a+)+", attack(candidate, n)))

    def test_restricted_search_suffix_comes_before_the_empty_suffix(self) -> None:
        # Hand-built, in the shape of (a+)+(?:b|$)|a* unanchored:
        #   0 [a] -> 0, 1;  1 [a] -> 0;  accepts of 0 and 1: ([a], [b], at_end True)
        #   2 [a] -> 2;     accept of 2: ([a], ANY, at_end True)   (accepts anywhere)
        #   initial (0, 2). Finding: cycles (0,0,0) and (0,1,0) on "aa".
        # Pumped: start ({0,2}, {}, F); "a" -> ({0,1,2}, [b] | ANY = ANY, T); again the
        # same. Total failure: impossible (flag true, every character fires).
        # SPEC: "restricted to the pumped states, with accepts of other states
        # ignored" is read as: states {0, 1}, pending set and flag from the accepts of
        # 0 and 1 only, so ([b], True).
        # Atoms (sets [a], [b], ANY): rest (sample "c"), [a], [b].
        #   "" fails (flag true). "c": not in [b], no transition reads it -> ({}, {},
        #   F): qualifies. So the restricted suffix is "c", then the empty suffix.
        automaton = Automaton(
            states=(State(0, A, 1), State(0, A, 2), State(1, A, 1)),
            transitions=(
                (Transition(0, A), Transition(1, A)),
                (Transition(0, A),),
                (Transition(2, A),),
            ),
            initial=(0, 2),
            accepts=(
                (Accept(A, B, True),),
                (Accept(A, B, True),),
                (Accept(A, ANY, True),),
            ),
            initial_accepts=(),
            retry=None,
        )
        atoms = partition_atoms(automaton)
        self.assertEqual(atoms, (ANY.subtract(AB), A, B))
        found = candidates(automaton, exponential(FINDING_A), atoms)
        # Then one one-character suffix per atom, in atom order, dropping any that
        # repeats "c" (section 5.4: duplicates are dropped), then the empty suffix.
        expected = [("", "aa", "c", False)]
        for atom in atoms:
            row = ("", "aa", chr(atom.sample()), False)
            if row not in expected:
                expected.append(row)
        expected.append(("", "aa", "", False))
        self.assertEqual(triples(found), expected)


class TestOrder(unittest.TestCase):
    # Every gadget state is initial and nothing accepts, so each finding gives prefix
    # "", its pump, suffix "" (the pumped flag is false) and total failure.

    def test_stable_sort_by_pump_length(self) -> None:
        automaton = eda_gadgets()
        atoms = partition_atoms(automaton)
        # Pump lengths 3, 2, 2: stable sort gives A, C, B.
        ambiguity = exponential(FINDING_B, FINDING_A, FINDING_C)
        found = candidates(automaton, ambiguity, atoms)
        self.assertEqual(
            triples(found),
            [("", "aa", "", True), ("", "cc", "", True), ("", "bbb", "", True)],
        )
        self.assertEqual([c.finding for c in found], [FINDING_A, FINDING_C, FINDING_B])
        # Reversed among equals: C before A.
        ambiguity = exponential(FINDING_B, FINDING_C, FINDING_A)
        found = candidates(automaton, ambiguity, atoms)
        self.assertEqual([c.finding for c in found], [FINDING_C, FINDING_A, FINDING_B])

    def test_duplicate_strings_are_dropped(self) -> None:
        automaton = eda_gadgets()
        atoms = partition_atoms(automaton)
        # Sorted: A, A swapped, C, B. A swapped gives ("", "aa", "") again: dropped.
        found = candidates(
            automaton,
            exponential(FINDING_B, FINDING_A, FINDING_A_SWAPPED, FINDING_C),
            atoms,
        )
        self.assertEqual([c.finding for c in found], [FINDING_A, FINDING_C, FINDING_B])

    def test_at_most_max_candidates_after_dropping_duplicates(self) -> None:
        # SPEC: read as de-duplicate first, then keep the first MAX_CANDIDATES. The
        # duplicate sits before C, so truncating first would give only A at limit 2.
        # Also assumes the limit is read from sisyphus.limits at call time.
        automaton = eda_gadgets()
        atoms = partition_atoms(automaton)
        ambiguity = exponential(FINDING_B, FINDING_A, FINDING_A_SWAPPED, FINDING_C)
        with mock.patch.object(limits, "MAX_CANDIDATES", 2):
            found = candidates(automaton, ambiguity, atoms)
        self.assertEqual([c.finding for c in found], [FINDING_A, FINDING_C])
        with mock.patch.object(limits, "MAX_CANDIDATES", 1):
            found = candidates(automaton, ambiguity, atoms)
        self.assertEqual([c.finding for c in found], [FINDING_A])

    def test_finding_with_an_empty_label_gives_none(self) -> None:
        automaton = eda_gadgets()
        broken = EdaFinding(0, (0, 0, 0), (0, 1, 0), (CharSet(), A))
        atoms = partition_atoms(automaton)
        self.assertEqual(candidates(automaton, exponential(broken), atoms), ())
        found = candidates(automaton, exponential(broken, FINDING_C), atoms)
        self.assertEqual([c.finding for c in found], [FINDING_C])


def prefix_automaton(with_long_route: bool) -> Automaton:
    """State 0 [ab] is initial. Short route 0 -a-> 1 -a-> 4, where 1 accepts anywhere
    (an accept with next_chars ANY and at_end true). Optional long route
    0 -b-> 2 -b-> 3 -b-> 4. The pivot 4 [c] loops: 4 -c-> 4, 4 -c-> 5, 5 -c-> 4."""
    states = [
        State(0, AB, 1),
        State(1, A, 1),
        State(2, B, 1),
        State(3, B, 1),
        State(4, C, 1),
        State(4, C, 2),
    ]
    transitions = [
        (Transition(1, A), Transition(2, B)),
        (Transition(4, A),),
        (Transition(3, B),),
        (Transition(4, B),),
        (Transition(4, C), Transition(5, C)),
        (Transition(4, C),),
    ]
    if not with_long_route:
        states[0] = State(0, A, 1)
        transitions[0] = (Transition(1, A),)
    accepts = ((), (Accept(A, ANY, True),), (), (), (), ())
    return Automaton(tuple(states), tuple(transitions), (0,), accepts, (), None)


PIVOT_FINDING = EdaFinding(4, (4, 4, 4), (4, 5, 4), (C, C))


class TestPrefixAvoidsAcceptsAnywhere(unittest.TestCase):
    def test_longer_prefix_avoiding_accepts_anywhere_state(self) -> None:
        # Shortest route "aa" passes state 1, which accepts anywhere; "bbb" does not.
        # Pumped after "bbb": "c" -> ({4,5}, {}, F), repeated: flag false, so "".
        automaton = prefix_automaton(with_long_route=True)
        found = candidates(
            automaton, exponential(PIVOT_FINDING), partition_atoms(automaton)
        )
        self.assertEqual(triples(found), [("bbb", "cc", "", True)])

    def test_unrestricted_search_when_no_other_route(self) -> None:
        # Only "aa" reaches 4. Pumped: after "aa" the configuration is ({4}, ANY, T)
        # (state 1's accept), but after each whole pump "cc" it is ({4,5}, {}, F), and
        # the pumped configuration is the union over the repeating cycle only, so the
        # empty suffix qualifies.
        automaton = prefix_automaton(with_long_route=False)
        found = candidates(
            automaton, exponential(PIVOT_FINDING), partition_atoms(automaton)
        )
        self.assertEqual(triples(found), [("aa", "cc", "", True)])

    def test_transitions_tried_in_priority_order(self) -> None:
        # Two routes of length 2 to the pivot 3: 0 -b-> 2 -b-> 3 is listed before
        # 0 -a-> 1 -a-> 3, and neither passes an accepts-anywhere state. Breadth
        # first in priority order reaches the pivot through 2 first: "bb".
        automaton = Automaton(
            states=(
                State(0, AB, 1),
                State(1, A, 1),
                State(2, B, 1),
                State(3, C, 1),
                State(3, C, 2),
            ),
            transitions=(
                (Transition(2, B), Transition(1, A)),
                (Transition(3, A),),
                (Transition(3, B),),
                (Transition(3, C), Transition(4, C)),
                (Transition(3, C),),
            ),
            initial=(0,),
            accepts=((), (), (), (), ()),
            initial_accepts=(),
            retry=None,
        )
        finding = EdaFinding(3, (3, 3, 3), (3, 4, 3), (C, C))
        found = candidates(automaton, exponential(finding), partition_atoms(automaton))
        self.assertEqual(triples(found), [("bb", "cc", "", True)])


class TestSetSearchBudget(unittest.TestCase):
    """Cost rule of docs/05-architecture.md section 5.4: each character read while
    pumping costs 1 + sum over the configuration's states s of (len(transitions[s]) +
    len(accepts[s])).

    Automaton: 0 [a] -> 0, 1 (no accepts); 1 [a] -> 0, accept ([a], [z], False).
    initial (0,), finding at 0 with cycles (0,0,0), (0,1,0): pump "aa", prefix "".
      pump 1, "a" from {0}:    1 + (2 + 0)           = 3 -> ({0,1}, {}, F)
      pump 1, "a" from {0,1}:  1 + (2 + 0) + (1 + 1) = 5 -> ({0,1}, [z], F) = C1
      pump 2, "a" from {0,1}:  5;  "a" from {0,1}: 5        -> C1 again, stop
    Total 3 + 5 + 5 + 5 = 18. The pumped flag is false, so the empty suffix qualifies
    without expanding anything, and the pivot is initial, so the prefix search looks
    at no transition.
    """

    # SPEC: the zero prefix cost assumes a pivot in automaton.initial is answered
    # without looking at any transition, as "a pivot in automaton.initial has the
    # empty prefix" suggests. Section 5.4 does not say whether characters of the
    # prefix read while computing the pumped configuration are charged as "read while
    # pumping"; this case has no prefix, so it does not depend on that. It also reads
    # the rule as charging each character once: computing the pumped configuration
    # again for the fallback search, when the total-failure search already succeeded,
    # is not part of the cost.

    def automaton(self) -> Automaton:
        return Automaton(
            states=(State(0, A, 1), State(0, A, 2)),
            transitions=((Transition(0, A), Transition(1, A)), (Transition(0, A),)),
            initial=(0,),
            accepts=((), (Accept(A, Z, False),)),
            initial_accepts=(),
            retry=None,
        )

    def run_with_limit(self, limit: int):
        automaton = self.automaton()
        atoms = partition_atoms(automaton)
        with mock.patch.object(limits, "MAX_SET_SEARCH_STEPS", limit):
            return candidates(automaton, exponential(FINDING_A), atoms)

    def test_exact_cost_is_allowed(self) -> None:
        self.assertEqual(triples(self.run_with_limit(18)), [("", "aa", "", True)])

    def test_one_below_raises_named_limit(self) -> None:
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            self.run_with_limit(17)
        self.assertEqual(caught.exception.limit, "state set search steps")
        self.assertEqual(caught.exception.maximum, 17)


class TestDeterminism(unittest.TestCase):
    def test_two_calls_agree(self) -> None:
        cases = [pipeline(r".*.*=.*", "search"), pipeline(r"(a|b|ab)*$", "search")]
        automaton = eda_gadgets()
        gadget_ambiguity = exponential(FINDING_B, FINDING_A, FINDING_C)
        cases.append((automaton, gadget_ambiguity, partition_atoms(automaton)))
        for automaton, ambiguity, atoms in cases:
            first = candidates(automaton, ambiguity, atoms)
            second = candidates(automaton, ambiguity, atoms)
            self.assertIsInstance(first, tuple)
            self.assertEqual(everything(first), everything(second))


if __name__ == "__main__":
    unittest.main()


class BlockedCandidateTests(unittest.TestCase):
    """The search-mode fallback of open question T15 (docs/05 section 5.4)."""

    def test_leading_character_blocks_an_anchored_first_branch(self) -> None:
        automaton, ambiguity, atoms = pipeline("^a+|a+$", "search")
        found = blocked_candidates(automaton, ambiguity, atoms)
        self.assertTrue(found)
        self.assertLessEqual(len(found), limits.MAX_CANDIDATES)
        for candidate in found:
            self.assertFalse(candidate.total_failure)
            self.assertEqual(len(candidate.prefix), 1)
        # Some candidate starts with a character ^a+ cannot match, and on it CPython's
        # own search has to try the second branch at every position.
        self.assertTrue(any(c.prefix != "a" and c.pump == "a" for c in found))
        hostile = [c for c in found if c.prefix != "a" and c.suffix not in ("", "a")][0]
        self.assertIsNone(re.search("^a+|a+$", attack(hostile, 20)))
