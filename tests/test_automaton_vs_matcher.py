"""The automaton means what the theory says it means: fuzz property F5 of
docs/06-test-plan.md sections 4.4 and 7, and the matcher's exhaustive counter it is
checked against.

What this module proves:

- ``matcher.count_consumptions(program, text, mode, budget)`` (docs/05-architecture.md
  section 5.6) explores every path of the exact program: ``MATCH`` counts as a failure,
  ``search`` tries every start position, and the result has one entry per character
  of ``text``, the number of ``CHAR`` steps that succeeded there. Its steps and budget
  work as in ``run``: a negative budget is refused, a call needing exactly ``budget``
  steps completes, and the call that would dispatch step ``budget + 1`` raises
  ``BudgetExceeded`` with ``steps == budget``.
- F5: for every pattern, text and mode, ``automaton.count_consumptions`` on the
  automaton ``T`` built from the analysis program gives the same tuple as
  ``matcher.count_consumptions`` on the exact program, whenever the analysis program has
  no ``DOLLAR`` assertion and no widened loop. Otherwise ``T`` over-approximates
  (docs/04-theory.md section 7) and its count is at least the matcher's at every
  position (docs/05-architecture.md section 4.4).
- The "at least" branch is not vacuous: for ``$`` and for a widened counted repeat the
  automaton's count is strictly larger on a hand-picked text.

Where expected values come from:

- Part 1 (``MatcherCountTests``, ``MatcherCountBudgetTests``): every tuple and every
  step count is a hand trace over the compile scheme of docs/05-architecture.md section
  4.3 and the matcher rules of section 5.6, written out in a comment beside it, in the
  manner of ``StepCountTests`` in tests/test_matcher_semantics.py. None was obtained by
  running the code under test.
- ``AutomatonOverApproximationTests``: hand traces over the construction of
  docs/05-architecture.md section 5.2 (states, edges, ``RETRY``) and the widening rule
  of section 4.3, written out beside each value.
- F5 itself has no recorded expected values: the two independent counters are compared
  with each other. The matcher side is the reference (docs/04-theory.md section 6, the
  first dependency of the ``LINEAR`` proof).

Patterns: a curated list holding every example the theory and the test plan name
(docs/04-theory.md sections 3 to 7, docs/06-test-plan.md section 4.4) plus word
boundaries, line anchors under flag ``m``, lazy loops and widened repeats; then trees
from ``support.generate_patterns``. Texts are every short string over a few characters
of the pattern plus boundary characters, and a few seeded strings up to ``LONGEST``.

Skips, each counted and bounded so that skipping cannot make the test pass:

- A generated pattern whose analysis raises ``AnalysisBudgetExceeded`` (copy, epsilon
  path, state or program size budget) is skipped; at most ``MAX_ANALYSIS_SKIPPED_SHARE``
  of the generated patterns may be. A curated pattern may never be: each is well inside
  every budget by construction.
- A case whose exhaustive matcher run needs more than ``COUNT_BUDGET`` steps is skipped;
  at most ``MAX_MATCHER_SKIPPED_SHARE`` of a family's cases may be.

``SISYPHUS_FUZZ`` sets the number of generated patterns, ``SISYPHUS_FUZZ_SEED`` the
seed.
"""

from __future__ import annotations

import itertools
import random
import unittest
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from sisyphus import automaton, limits, matcher
from sisyphus.errors import AnalysisBudgetExceeded
from sisyphus.matcher import BudgetExceeded
from sisyphus.parser import parse
from sisyphus.program import Program, build_program
from sisyphus.syntax import DOLLAR, Alt, Cat, Char, Group, Node, Repeat
from tests import support

MODES = ("search", "match", "fullmatch")

# Steps one exhaustive matcher run may take before its case is skipped. Texts are at
# most LONGEST characters; only a pattern with nested loops over a long run of one
# character gets near it.
COUNT_BUDGET = 20_000

# After this many cases of one pattern exceed COUNT_BUDGET, its remaining cases are
# counted as skipped unrun, so one such pattern cannot spend the budget on every text.
BUDGET_HITS_PER_PATTERN = 3

# Most of a family's cases that may be skipped by COUNT_BUDGET.
MAX_MATCHER_SKIPPED_SHARE = 0.05

# Most of the generated patterns whose analysis may stop on AnalysisBudgetExceeded.
# Estimated before the analysis existed, by applying the copy-budget and widening rules
# of docs/05-architecture.md section 4.3 to the generated trees: 1% to 4% stop on the
# copy budget, depending on the seed. The rest of the margin is for the epsilon-path
# and state budgets, which the estimate did not model.
MAX_ANALYSIS_SKIPPED_SHARE = 0.10

DEFAULT_GENERATED = 60
REPORTED_FAILURES = 10

# Texts. The longest text, and the most strings one exhaustive set may hold: curated
# alphabets are combined exhaustively up to the greatest length that stays within it.
LONGEST = 6
EXHAUSTIVE_LIMIT = 130
LONGER_COUNT = 6
# For generated patterns: CORE_SIZE pattern characters exhaustively up to CORE_LENGTH,
# pattern plus boundary characters up to FULL_LENGTH, then LONGER_COUNT seeded strings.
CORE_SIZE = 3
CORE_LENGTH = 3
FULL_LENGTH = 2
# A newline, a non-word character, an ASCII word character, and a word character only
# outside ASCII mode, so $, ^ under m, \b, \B and flag a are all exercised.
BOUNDARY_CHARACTERS = ("\n", "!", "_", "\xe9")

Counts = Tuple[int, ...]

# A class matching only 'a'. CPython's _parse_sub (sre_parse.py in 3.9, re/_parser.py
# from 3.11) factors a first item common to every option out of an alternation ('a|a'
# is 'a' then two empty options, 'a|ab' is 'a' then '' or 'b') and merges options that
# are each one literal or one non-negated class ('a|b' is '[ab]'); the parser does the
# same. A negated class is neither merged nor equal to a literal a, so next to 'a' it
# stays an option of its own (re._parser.parse(pattern).dump() keeps a BRANCH for each
# pattern below that uses it). 0x60 is '`' and 0x62 is 'b'.
ONLY_A = "[^\\x00-\\x60\\x62-\\U0010ffff]"


def exact_program(pattern: str, flags: str = "") -> Program:
    return build_program(parse(pattern, flags))


def analysis_program(pattern: str, flags: str = "") -> Program:
    return build_program(parse(pattern, flags), analysis=True)


# ---------------------------------------------------------------------------------
# Part 1: matcher.count_consumptions on the exact program.


class MatcherCountTests(unittest.TestCase):
    """Hand-traced results of the exhaustive counter. Each comment lists the program
    (docs/05-architecture.md section 4.3), then every path the matcher explores, with
    ``MATCH`` treated as a failure."""

    def assert_counts(
        self, pattern: str, text: str, modes: Sequence[str], expected: Counts
    ) -> None:
        program = exact_program(pattern)
        for mode in modes:
            with self.subTest(pattern=pattern, text=text, mode=mode):
                self.assertEqual(
                    matcher.count_consumptions(
                        program, text, mode, limits.MAX_STEPS_PER_RUN
                    ),
                    expected,
                )

    def test_greedy_star_consumes_each_character_once_from_one_start(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 0, None, greedy, 2, 5; 2 LOOP_ITER 0;
        # 3 CHAR a; 4 JMP 1; 5 MATCH.
        # One path consumes a at 0 and a at 1, then fails CHAR a at the end; each
        # LOOP_CHECK left an exit choice, and each exit reaches MATCH, a failure.
        # No other path consumes anything.
        self.assert_counts("a*", "aa", ("match", "fullmatch"), (1, 1))

    def test_greedy_star_in_search_adds_the_paths_of_each_start(self):
        # Program as above. Start 0: a at 0 and a at 1. Start 1: a at 1. Start 2:
        # CHAR a fails at the end.
        self.assert_counts("a*", "aa", ("search",), (1, 2))

    def test_two_equal_options_consume_on_two_paths(self):
        # (a|ONLY_A)b: 0 SAVE 0; 1 SPLIT 2, 4; 2 CHAR a; 3 JMP 5; 4 CHAR [a];
        # 5 SAVE 1; 6 CHAR b; 7 MATCH.
        # Option 2: a at 0, b at 1, MATCH fails. Option 4: a at 0, b at 1, MATCH
        # fails. Search starts 1 and 2 fail both CHARs (on "b", at the end).
        self.assert_counts("(a|" + ONLY_A + ")b", "ab", MODES, (2, 2))

    def test_one_letter_written_twice_is_factored_out(self):
        # CPython parses (a|a)b as group 1 holding LITERAL a then a BRANCH of two
        # empty options, then LITERAL b: one CHAR a, then two paths to CHAR b.
        # a at 0 once; b at 1 on both paths; MATCH fails. Search starts 1 and 2 fail
        # CHAR a.
        self.assert_counts("(a|a)b", "ab", MODES, (1, 2))

    def test_counted_loop_in_search_counts_every_start(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 2, 2, greedy, 2, 5; 2 LOOP_ITER 0;
        # 3 CHAR a; 4 JMP 1; 5 MATCH.
        # No choice is ever pushed: below the minimum LOOP_CHECK goes to the body, at
        # the maximum to the exit. Start 0: a at 0, a at 1, MATCH fails. Start 1: a at
        # 1, a at 2, MATCH fails. Start 2: a at 2, then CHAR a fails at the end.
        # Start 3: CHAR a fails at the end.
        self.assert_counts("a{2}", "aaa", ("search",), (1, 2, 2))

    def test_counted_loop_in_match_mode_counts_one_start(self):
        # Program and start 0 as above: a at 0, a at 1, and nothing at 2.
        self.assert_counts("a{2}", "aaa", ("match", "fullmatch"), (1, 1, 0))

    def test_star_of_star_counts_both_ways_into_the_second_character(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 0, None, greedy, 2, 11; 2 LOOP_ITER 0;
        # 3 SAVE 0; 4 LOOP_INIT 1; 5 LOOP_CHECK 1, 0, None, greedy, 6, 9;
        # 6 LOOP_ITER 1; 7 CHAR a; 8 JMP 5; 9 SAVE 1; 10 JMP 1; 11 MATCH.
        # Outer iteration starts at 0 (its last start is now 0); the inner loop
        # consumes a at 0. At 1, two paths consume a: the inner loop goes on, or it
        # exits and a new outer iteration starts at 1 (allowed: 1 is not 0) whose
        # inner loop consumes a at 1. Every other path consumes nothing: an inner
        # loop exiting at 0 meets an outer LOOP_ITER refused at 0, at 2 every CHAR a
        # fails at the end, and the exits reach MATCH.
        self.assert_counts("(a*)*", "aa", ("match", "fullmatch"), (1, 2))

    def test_star_of_star_in_search_adds_the_second_start(self):
        # Program and start 0 as above: (1, 2). Start 1: one outer iteration whose
        # inner loop consumes a at 1. Start 2: nothing.
        self.assert_counts("(a*)*", "aa", ("search",), (1, 3))

    def test_dollar_before_a_final_newline_is_passed_but_consumes_nothing(self):
        # 0 CHAR a; 1 ASSERT DOLLAR; 2 MATCH.
        # a at 0; DOLLAR holds at 1, before the final newline; MATCH fails. Nothing
        # consumes the newline. Search starts 1 and 2 fail CHAR a.
        self.assert_counts("a$", "a\n", MODES, (1, 0))

    def test_exploration_continues_after_match_is_reached(self):
        # a|ONLY_A b: 0 SPLIT 1, 3; 1 CHAR a; 2 JMP 5; 3 CHAR [a]; 4 CHAR b; 5 MATCH.
        # run() in match mode stops at the first MATCH, after a at 0 (re.match gives
        # span (0, 1)). The counter treats that MATCH as a failure and goes on to
        # option 3: a at 0, b at 1, MATCH fails. Search start 1 fails both CHARs on
        # "b", start 2 fails both at the end.
        pattern = "a|" + ONLY_A + "b"
        self.assertEqual(
            matcher.run(exact_program(pattern), "ab", mode="match").match.span, (0, 1)
        )
        self.assert_counts(pattern, "ab", MODES, (2, 1))

    def test_empty_text_gives_an_empty_tuple(self):
        # One entry per character of the text, and there are none.
        self.assert_counts("a*", "", MODES, ())


class MatcherCountBudgetTests(unittest.TestCase):
    """Steps and budget work as in ``run`` (docs/05-architecture.md section 5.6). Step
    totals are hand traces; each dispatch is numbered."""

    # a|ONLY_A b on "ab" in match mode, program as in
    # test_exploration_continues_after_match_is_reached: 1 SPLIT (push 3 at 0),
    # 2 CHAR a (0 -> 1), 3 JMP, 4 MATCH fails, back to 3 at 0: 5 CHAR [a] (0 -> 1),
    # 6 CHAR b (1 -> 2), 7 MATCH fails. Nothing left. run() needs 4 steps here; the
    # counter needs 7.
    ALTERNATION = "a|" + ONLY_A + "b"
    ALTERNATION_STEPS = 7

    # a* on "aa" in search mode. Program: 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 0, None,
    # greedy, 2, 5; 2 LOOP_ITER 0; 3 CHAR a; 4 JMP 1; 5 MATCH.
    # Start 0: 1 LOOP_INIT, 2 LOOP_CHECK (push 5 at 0), 3 LOOP_ITER, 4 CHAR a, 5 JMP,
    # 6 LOOP_CHECK (push 5 at 1), 7 LOOP_ITER, 8 CHAR a, 9 JMP, 10 LOOP_CHECK (push 5
    # at 2), 11 LOOP_ITER (start 2 differs from 1), 12 CHAR a fails at the end,
    # 13 MATCH fails (from 5 at 2), 14 MATCH fails (5 at 1), 15 MATCH fails (5 at 0).
    # Start 1: 16 LOOP_INIT, 17 LOOP_CHECK (push 5 at 1), 18 LOOP_ITER, 19 CHAR a,
    # 20 JMP, 21 LOOP_CHECK (push 5 at 2), 22 LOOP_ITER, 23 CHAR a fails, 24 MATCH
    # fails, 25 MATCH fails.
    # Start 2: 26 LOOP_INIT, 27 LOOP_CHECK (push 5 at 2), 28 LOOP_ITER, 29 CHAR a
    # fails, 30 MATCH fails.
    SEARCH_STEPS = 30

    def test_negative_budget_is_refused(self):
        with self.assertRaises(ValueError):
            matcher.count_consumptions(exact_program("a"), "a", "match", -1)

    def test_zero_budget_raises_before_the_first_dispatch(self):
        with self.assertRaises(BudgetExceeded) as caught:
            matcher.count_consumptions(exact_program("a"), "a", "match", 0)
        self.assertEqual(caught.exception.steps, 0)

    def test_count_needing_exactly_the_budget_completes(self):
        counts = matcher.count_consumptions(
            exact_program(self.ALTERNATION), "ab", "match", self.ALTERNATION_STEPS
        )
        self.assertEqual(counts, (2, 1))

    def test_count_one_step_over_the_budget_raises_with_steps_equal_to_budget(self):
        # The last dispatch is the MATCH reached after option 3, which run() never
        # reaches.
        budget = self.ALTERNATION_STEPS - 1
        with self.assertRaises(BudgetExceeded) as caught:
            matcher.count_consumptions(
                exact_program(self.ALTERNATION), "ab", "match", budget
            )
        self.assertEqual(caught.exception.steps, budget)

    def test_search_count_needing_exactly_the_budget_completes(self):
        counts = matcher.count_consumptions(
            exact_program("a*"), "aa", "search", self.SEARCH_STEPS
        )
        self.assertEqual(counts, (1, 2))

    def test_search_count_runs_out_on_the_last_start(self):
        # Steps add up across start positions: the final MATCH at start 2 would be
        # step 30.
        budget = self.SEARCH_STEPS - 1
        with self.assertRaises(BudgetExceeded) as caught:
            matcher.count_consumptions(exact_program("a*"), "aa", "search", budget)
        self.assertEqual(caught.exception.steps, budget)


# ---------------------------------------------------------------------------------
# The automaton over-approximates, strictly, where the spec says it may.


class AutomatonOverApproximationTests(unittest.TestCase):
    """Cases where ``T`` has more paths than the matcher, traced by hand over
    docs/05-architecture.md section 5.2. They show that the "at least" comparison in
    the agreement tests below is not vacuous."""

    def counts_on_both_sides(
        self, pattern: str, text: str, mode: str
    ) -> Tuple[Counts, Counts]:
        exact = matcher.count_consumptions(
            exact_program(pattern), text, mode, limits.MAX_STEPS_PER_RUN
        )
        built = automaton.build_automaton(analysis_program(pattern), mode)
        return exact, automaton.count_consumptions(built, text)

    def test_dollar_lets_t_consume_a_newline_that_is_not_last(self):
        # Exact: 0 CHAR a; 1 ASSERT DOLLAR; 2 CHAR \n; 3 MATCH. On "a\n\n": a at 0;
        # DOLLAR at 1 fails (the newline at 1 is not the last character); every
        # later start fails CHAR a. Matcher: (1, 0, 0) in both modes.
        # T: DOLLAR narrows the next character to "\n, or end" only, so the walk from
        # the state of CHAR a reaches CHAR \n with effective set {\n}. States: A
        # (CHAR a), N (CHAR \n), and in search RETRY. Edges: A -> N on {a};
        # RETRY -> RETRY and RETRY -> A on ANY; N reaches only MATCH.
        # Position 0: A contains "a": 1. Position 1: paths on "a" ending in a state
        # holding "\n": A -> N only: 1. Position 2: N has no edge, and A does not
        # hold "\n": 0. The same in search, since RETRY -> A ends in A.
        for mode in ("match", "search"):
            with self.subTest(mode=mode):
                exact, over = self.counts_on_both_sides("a$\n", "a\n\n", mode)
                self.assertEqual(exact, (1, 0, 0))
                self.assertEqual(over, (1, 1, 0))

    def test_widened_repeat_lets_t_leave_the_loop_early(self):
        # a{65} costs 65 copies, over MAX_COUNTED_COPIES, and its body cannot match
        # the empty string, so the analysis widens it to the natural loop a+
        # (minimum min(65, 1) = 1, no maximum; docs/05-architecture.md section 4.3).
        self.assertTrue(analysis_program("a{65}a").widened)
        # Exact on "aa": the loop must run 65 times, so no path ever leaves it:
        # a at 0, a at 1, then CHAR a fails at the end. Match: (1, 1). Search adds
        # start 1, a at 1: (1, 2).
        # T: the start walk passes the mandatory first iteration to L (the loop's
        # CHAR a). From L the walk either iterates again, to L, or exits, to F (the
        # final CHAR a). Edges L -> L and L -> F on {a}; in search also RETRY ->
        # RETRY and RETRY -> L. Match, position 1: L -> L and L -> F: 2. Search,
        # position 1: those two plus RETRY -> L: 3. Position 0: L alone: 1.
        expected = {"match": ((1, 1), (1, 2)), "search": ((1, 2), (1, 3))}
        for mode, (exact_counts, over_counts) in expected.items():
            with self.subTest(mode=mode):
                exact, over = self.counts_on_both_sides("a{65}a", "aa", mode)
                self.assertEqual(exact, exact_counts)
                self.assertEqual(over, over_counts)


# ---------------------------------------------------------------------------------
# Part 2: F5, agreement between the two counters.

# (pattern, flags, characters the texts are made of). Every curated pattern is inside
# every analysis budget: no counted repeat writes out more than 64 copies except the
# ones meant to be widened, whose bodies cannot match the empty string.
CURATED_PATTERNS: Tuple[Tuple[str, str, str], ...] = (
    # docs/04-theory.md sections 1, 3.1 and 5; docs/06-test-plan.md section 4.4.
    ("a", "", "a!"),
    ("ab", "", "ab"),
    ("a|b", "", "ab"),
    # Alternations CPython keeps as a BRANCH (a|b and (a|a)* are rewritten, see
    # ONLY_A).
    ("a|bc", "", "abc"),
    ("(a|" + ONLY_A + ")*", "", "a!"),
    ("a*", "", "a!"),
    ("(a+)+", "", "a!"),
    ("(a+)+$", "", "a!\n"),
    ("(a|a)*", "", "a!"),
    ("(a*)*", "", "a!"),
    ("(a*)+", "", "a!"),
    ("a*a*", "", "a!"),
    ("a*a*a*", "", "a!"),
    ("(a|ab)*", "", "ab!"),
    ("((a*)*)*", "", "a!"),
    ("(()*)*", "", "a"),
    ("(()*)*a", "", "a!"),
    ("(|a)*", "", "a!"),
    ("(a?)*", "", "a!"),
    ("(x(a*)+)*$", "", "xa\n"),
    ("(x(a*)+)*", "", "xa!"),
    ("(x(a*)*)*\\Z", "", "xa!"),
    ("(xa*)*$", "", "xa\n"),
    # Counted repeats written out as copies.
    ("a{2,3}", "", "a!"),
    ("a{2}", "", "a"),
    ("a{0,2}b", "", "ab"),
    ("a{2,}", "", "a!"),
    ("(?:a|){3}", "", "a!"),
    ("(?:a|){0,3}", "", "a!"),
    ("(?:()|a){0,3}$", "", "a\n"),
    ("(?:()|a){0,3}\\Z", "", "a!"),
    ("(?:a*){2}b", "", "ab"),
    ("(?:a*){2,}", "", "a!"),
    ("(?:a{2}|a){2,3}", "", "a!"),
    ("(?:(?:a|){2}){2}", "", "a!"),
    ("a{64}", "", "a"),
    # Counted repeats over the copy budget, widened.
    ("a{70}", "", "a!"),
    ("a{65}a", "", "a!"),
    ("(?:ab){70}", "", "ab"),
    ("a{65,}?a", "", "a!"),
    # Lazy loops.
    ("a*?", "", "a!"),
    ("(a+?)+?", "", "a!"),
    ("(a*?)*", "", "a!"),
    ("(a*)*?", "", "a!"),
    ("(a|ab)*?b", "", "ab"),
    ("a{2,3}?", "", "a!"),
    ("(?:a|){2,3}?", "", "a!"),
    ("(?:a*?){2}b", "", "ab"),
    # Word boundaries.
    ("\\b", "", "a!"),
    ("\\B", "", "a!"),
    ("\\ba+\\b", "", "a!"),
    ("(?:\\ba|!\\B)*", "", "a!"),
    ("(\\b|\\B)*a", "", "a!"),
    ("(?:\\b|a)+", "", "a!"),
    ("a*\\B!*", "", "a!"),
    ("(?:a\\b|\\Ba)*!", "", "a!"),
    ("\\b(?:\xe9|a)+\\b", "a", "a\xe9!"),
    ("\\b(?:\xe9|a)+\\b", "", "a\xe9!"),
    # Line anchors, with and without flag m.
    ("^a*$", "m", "a\n"),
    ("(?:^a|$\\n)*", "m", "a\n"),
    ("(?:^|a)*$", "m", "a\n"),
    ("(a$\\n^)+", "m", "a\n"),
    ("^", "m", "a\n"),
    ("^a*\\Z", "", "a\n"),
    ("(?:^a)*", "", "a"),
    ("a*$", "", "a\n"),
    ("\\Aa|a\\Z", "", "a\n"),
    ("a$\\n", "", "a\n"),
    # Dot and classes.
    ("(.|\\n)*", "", "a\n"),
    ("(.|\\n)*", "s", "a\n"),
    ("(?:[ab]|a)*", "", "ab"),
    ("[^\\s\\S]*a", "", "a"),
)


class CaseResult(NamedTuple):
    pattern: str
    flags: str
    mode: str
    text: str
    expected: str
    matcher_counts: str
    automaton_counts: str

    def describe(self) -> str:
        return (
            "pattern=%a flags=%a mode=%s text=%a  required %s  matcher=%s automaton=%s"
            % self
        )


class Tally:
    """Counts for one family of patterns, and its disagreements in order found."""

    def __init__(self) -> None:
        self.patterns = 0
        self.analysis_skipped: List[Tuple[str, str, str]] = []
        self.cases = 0
        self.compared = 0
        self.compared_at_least = 0
        self.budget_skipped = 0
        self.budget_skipped_patterns: Dict[Tuple[str, str], int] = {}
        self.largest_count = 0
        self.disagreements: List[CaseResult] = []

    def skip_cases(self, pattern: str, flags: str, count: int) -> None:
        self.budget_skipped += count
        key = (pattern, flags)
        self.budget_skipped_patterns[key] = (
            self.budget_skipped_patterns.get(key, 0) + count
        )

    def problems(self, max_analysis_skipped_share: float) -> Optional[str]:
        """A report if anything is wrong, else None."""
        too_many_cases_skipped = (
            self.budget_skipped > MAX_MATCHER_SKIPPED_SHARE * self.cases
        )
        too_many_patterns_skipped = (
            len(self.analysis_skipped) > max_analysis_skipped_share * self.patterns
        )
        if not (
            self.disagreements
            or too_many_cases_skipped
            or too_many_patterns_skipped
            or self.compared == 0
        ):
            return None
        lines = [
            "%d disagreements; %d patterns, %d skipped by an analysis budget (at most "
            "%.0f%% allowed); %d cases: %d compared (%d of them as 'at least'), %d "
            "skipped by the %d-step matcher budget (at most %.0f%% allowed)"
            % (
                len(self.disagreements), self.patterns, len(self.analysis_skipped),
                max_analysis_skipped_share * 100, self.cases, self.compared,
                self.compared_at_least, self.budget_skipped, COUNT_BUDGET,
                MAX_MATCHER_SKIPPED_SHARE * 100,
            )
        ]
        for found in self.disagreements[:REPORTED_FAILURES]:
            lines.append("  " + found.describe())
        if self.analysis_skipped:
            lines.append("skipped by an analysis budget:")
            for pattern, flags, reason in self.analysis_skipped[:REPORTED_FAILURES]:
                lines.append("  pattern=%a flags=%a  %s" % (pattern, flags, reason))
        if self.budget_skipped_patterns:
            lines.append("cases skipped by the matcher budget, by pattern:")
            skipped = list(self.budget_skipped_patterns.items())[:REPORTED_FAILURES]
            for (pattern, flags), count in skipped:
                lines.append(
                    "  pattern=%a flags=%a skipped=%d" % (pattern, flags, count)
                )
        return "\n".join(lines)


def over_approximates(program: Program) -> bool:
    """Whether docs/05-architecture.md section 4.4 allows ``T`` more paths than the
    matcher: the analysis program has a ``DOLLAR`` assertion or a widened loop."""
    if program.widened:
        return True
    return any(
        instruction[0] == "ASSERT" and instruction[1] == DOLLAR
        for instruction in program.instructions
    )


def agrees(matcher_counts: Counts, automaton_counts: Counts, at_least: bool) -> bool:
    if not at_least:
        return automaton_counts == matcher_counts
    return len(automaton_counts) == len(matcher_counts) and all(
        ours >= theirs for ours, theirs in zip(automaton_counts, matcher_counts)
    )


def check_pattern(
    tally: Tally, pattern: str, flags: str, texts: List[str], curated: bool
) -> None:
    """Compare both counters on every text in every mode. A curated pattern that hits
    an analysis budget is a disagreement; a generated one is skipped and counted."""
    tally.patterns += 1
    parsed = parse(pattern, flags)
    exact = build_program(parsed)
    try:
        analysis = build_program(parsed, analysis=True)
        automata = {mode: automaton.build_automaton(analysis, mode) for mode in MODES}
    except AnalysisBudgetExceeded as err:
        if curated:
            tally.disagreements.append(CaseResult(
                pattern, flags, "build", "", "an automaton",
                "-", "AnalysisBudgetExceeded: %s" % err))
        else:
            tally.analysis_skipped.append((pattern, flags, str(err)))
        return
    at_least = over_approximates(analysis)
    required = "at least" if at_least else "equal"
    cases = [(text, mode) for text in texts for mode in MODES]
    tally.cases += len(cases)
    budget_hits = 0
    for number, (text, mode) in enumerate(cases):
        if budget_hits >= BUDGET_HITS_PER_PATTERN:
            tally.skip_cases(pattern, flags, len(cases) - number)
            return
        try:
            matcher_counts = matcher.count_consumptions(exact, text, mode, COUNT_BUDGET)
        except BudgetExceeded:
            budget_hits += 1
            tally.skip_cases(pattern, flags, 1)
            continue
        try:
            automaton_counts = automaton.count_consumptions(automata[mode], text)
        except Exception as err:  # Any exception is a failure to report, not a skip.
            tally.disagreements.append(CaseResult(
                pattern, flags, mode, text, required, repr(matcher_counts),
                "%s: %s" % (type(err).__name__, err)))
            continue
        tally.compared += 1
        if at_least:
            tally.compared_at_least += 1
        tally.largest_count = max((tally.largest_count,) + tuple(matcher_counts))
        if not agrees(matcher_counts, automaton_counts, at_least):
            tally.disagreements.append(CaseResult(
                pattern, flags, mode, text, required, repr(matcher_counts),
                repr(automaton_counts)))


# ---------------------------------------------------------------------------------
# Texts.


def all_strings(alphabet: Sequence[str], longest: int) -> List[str]:
    texts = []
    for length in range(longest + 1):
        texts.extend(
            "".join(chars) for chars in itertools.product(alphabet, repeat=length)
        )
    return texts


def exhaustive_length(size: int) -> int:
    """The greatest length up to LONGEST whose strings over ``size`` characters number
    at most EXHAUSTIVE_LIMIT, counting every shorter length too."""
    longest = 0
    while longest < LONGEST:
        total = sum(size ** length for length in range(longest + 2))
        if total > EXHAUSTIVE_LIMIT:
            break
        longest += 1
    return longest


def seeded_rng(pattern: str, flags: str) -> random.Random:
    # Seeding with a string is deterministic across processes, unlike hash().
    return random.Random("%d %r %r" % (support.FUZZ_SEED, pattern, flags))


def curated_texts(pattern: str, flags: str, alphabet: str) -> List[str]:
    longest = exhaustive_length(len(alphabet))
    texts = all_strings(alphabet, longest)
    if longest < LONGEST:
        rng = seeded_rng(pattern, flags)
        for char in alphabet:
            texts.append(char * LONGEST)
        for _ in range(LONGER_COUNT):
            length = rng.randint(longest + 1, LONGEST)
            texts.append("".join(rng.choice(alphabet) for _ in range(length)))
    return list(dict.fromkeys(texts))


def pattern_characters(tree: Node) -> Tuple[str, ...]:
    """One sample character per class, in the order the classes appear."""
    samples: List[str] = []
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, Char):
            code_point = node.charset.sample()
            if code_point is not None and chr(code_point) not in samples:
                samples.append(chr(code_point))
        elif isinstance(node, Cat):
            stack.extend(reversed(node.items))
        elif isinstance(node, Alt):
            stack.extend(reversed(node.options))
        elif isinstance(node, (Repeat, Group)):
            stack.append(node.body)
    return tuple(samples)


def generated_texts(pattern: str, flags: str, characters: Tuple[str, ...]) -> List[str]:
    core = characters[:CORE_SIZE]
    full = core + tuple(c for c in BOUNDARY_CHARACTERS if c not in core)
    texts = all_strings(core, CORE_LENGTH) + all_strings(full, FULL_LENGTH)
    for char in core:
        texts.append(char * LONGEST)
    rng = seeded_rng(pattern, flags)
    for _ in range(LONGER_COUNT):
        length = rng.randint(CORE_LENGTH + 1, LONGEST)
        texts.append("".join(rng.choice(full) for _ in range(length)))
    return list(dict.fromkeys(texts))


# ---------------------------------------------------------------------------------
# Tests.


class TextTests(unittest.TestCase):
    """The text generators cover what the agreement tests rely on."""

    def test_exhaustive_length_stays_within_the_limit(self):
        # 1 + 2 + ... + 2**6 = 127 <= 130; 1 + 3 + 9 + 27 + 81 = 121 <= 130 but adding
        # 243 is not; 1 + 4 + 16 + 64 = 85 <= 130 but adding 256 is not.
        self.assertEqual(exhaustive_length(1), 6)
        self.assertEqual(exhaustive_length(2), 6)
        self.assertEqual(exhaustive_length(3), 4)
        self.assertEqual(exhaustive_length(4), 3)

    def test_curated_texts_include_the_longest_run_of_each_character(self):
        texts = curated_texts("(a|ab)*", "", "ab!")
        for char in "ab!":
            self.assertIn(char * LONGEST, texts)
        self.assertIn("", texts)
        self.assertLessEqual(max(len(text) for text in texts), LONGEST)


class AgreementTests(unittest.TestCase):
    """F5 on each family of patterns. One failure lists every kind of problem."""

    def test_curated_patterns_agree_in_all_three_modes(self):
        tally = Tally()
        for pattern, flags, alphabet in CURATED_PATTERNS:
            check_pattern(
                tally, pattern, flags, curated_texts(pattern, flags, alphabet), True
            )
        report = tally.problems(max_analysis_skipped_share=0.0)
        if report is not None:
            self.fail(report)
        # Multiplicity was exercised: (a|a)* parses as in CPython, group 1 holding
        # LITERAL a then a BRANCH of two empty options, so from start 0 every a is
        # followed by two paths into the next iteration and 2**5 paths reach and
        # consume the sixth a of "aaaaaa" (docs/04-theory.md section 5). Some count
        # is therefore above 1.
        self.assertGreater(tally.largest_count, 1)
        # Both kinds of comparison ran: the curated list has patterns with $ and with
        # widened repeats, and patterns with neither.
        self.assertGreater(tally.compared_at_least, 0)
        self.assertGreater(tally.compared - tally.compared_at_least, 0)

    def test_generated_patterns_agree_in_all_three_modes(self):
        count = support.fuzz_count(DEFAULT_GENERATED)
        tally = Tally()
        for generated in support.generate_patterns(support.FUZZ_SEED + 11, count):
            pattern, flags = support.print_generated(generated)
            if len(pattern) > limits.MAX_PATTERN_LENGTH:
                continue
            texts = generated_texts(pattern, flags, pattern_characters(generated.tree))
            check_pattern(tally, pattern, flags, texts, False)
        report = tally.problems(MAX_ANALYSIS_SKIPPED_SHARE)
        if report is not None:
            self.fail(report)

    def test_curated_list_holds_the_theory_examples(self):
        # The examples of docs/04-theory.md sections 3 to 7 and docs/06-test-plan.md
        # section 4.4; dropping one from the list must fail here.
        listed = {(pattern, flags) for pattern, flags, _ in CURATED_PATTERNS}
        for pattern in (
            "(a+)+", "(a|a)*", "(a*)*", "a*a*", "(a|ab)*", "((a*)*)*", "(()*)*",
            "(|a)*", "(a?)*", "(x(a*)+)*$", "a{2,3}", "(?:a|){3}",
            "(?:()|a){0,3}$", "(?:a*){2}b", "a{70}",
        ):
            with self.subTest(pattern=pattern):
                self.assertIn((pattern, ""), listed)


if __name__ == "__main__":
    unittest.main()
