"""The reference matcher reproduces, in step counts, every growth class that
docs/10-experiments.md measured on CPython's ``re`` (the M2 exit test in
docs/07-build-schedule.md).

Each test builds the experiment's own input, ``pump * n + suffix``, runs the matcher in
``search`` mode as the experiments ran ``re.search``, collects the step count at several
``n``, and asserts the growth class the experiment read from its timings:

- exponential: every added pump multiplies the steps by at least a fixed factor;
- polynomial of degree ``d``: doubling ``n`` multiplies the steps by about ``2 ** d``;
- linear: doubling ``n`` at most about doubles the steps.

One test adds ``match`` mode, for ``(xa*)*$``, whose flat reading holds only from a
single start position (section 5.2 below).

Where expected values come from:

- Growth classes and factor floors: the CPython 3.14.7 timings in docs/10-experiments.md.
  Each test states the arithmetic that turns the timings into its floor. A timing is
  one run per point and rough, so floors sit well below the measured rates.
- Why a pattern has the class it has: path counting over the compile scheme of
  docs/05-architecture.md section 4.3, written out where a test depends on it.
- The one match result asserted (section 6) comes from ``re`` on the running
  interpreter. Span ``(0, n + 1)`` with group 1 unset was checked for n = 8 to 13 on
  CPython 3.10.22, 3.12.15 and 3.14.7, which agree.

No step count from the matcher was copied into this file, and no exact step count is
asserted here.

Sizes: n ranges are chosen so that no run needs more than about 300,000 steps and the
module runs in seconds. Every run has the budget ``MAX_STEPS_PER_RUN`` from
``sisyphus/limits.py``, which leaves room above that.

Measured cases this module does not reproduce, and why:

- ``(a+)++$`` (section 4): possessive quantifiers are outside the dialect and rejected.
- ``(?>a+)+$`` (section 4): atomic groups are outside the dialect and rejected.
- ``(.*a){8}$`` (sections 2 and 3): the experiment read "steep polynomial" from a
  per-character rate that fell from 1.81 to 1.44 between n = 14 and n = 26. At smaller
  n the rate is still near 2 and cannot be told apart from an exponential. Where the
  fall shows, re took 0.014 s at n = 18 and 0.084 s at n = 22, against 0.031 s for
  ``(a+)+$`` at n = 18. That row has at least 2 ** 17 = 131,072 failing paths from
  start position 0 alone at n = 18, each several instructions long, so a run of that
  size is far above the 300,000 steps this module allows itself. Its exact degree is
  still listed as unmeasured in docs/10-experiments.md section 8.

The section 5.1 match results are matcher semantics, tested with the other semantics
rules, not here.
"""

from __future__ import annotations

import re
import unittest
from typing import List, Optional, Sequence, Tuple

from sisyphus.limits import MAX_STEPS_PER_RUN
from sisyphus.matcher import run
from sisyphus.parser import parse
from sisyphus.program import build_program

# Floor on the growth per added pump for rows the experiments timed at about 2x per
# character. The lowest per-character rate any such row showed was 1.78, for
# (a+)+b|a*c between n = 14 and 18 (10.1x over four characters, 10.1 ** 0.25 = 1.78).
# Path counting gives exactly two paths per pump for each of these rows, so the floor
# sits well under both the measurement and the theory.
DOUBLING_FLOOR = 1.5

# Floor for (a|aa)+$, whose paths are the ways to write n as a sum of ones and twos: a
# Fibonacci number, growing by the golden ratio, 1.618, per character. Measured: 4.2x,
# 5.6x and 4.4x per four characters, so 1.43, 1.54 and 1.45 per character.
FIBONACCI_FLOOR = 1.3

# Polynomial degree tolerance, in log2 of the doubling ratio. Lower-order terms pull the
# ratio below 2 ** d at small n. Bands of half-width 0.4 around adjacent integers leave
# a gap of 0.2 between them, so a band cannot accept a neighbouring degree.
DEGREE_TOLERANCE = 0.4

# Ceiling on the doubling ratio for linear growth: c * n + k with k >= 0 at most doubles,
# and 0.2 above that allows for a small negative constant.
LINEAR_CEILING = 2.2

Groups = Tuple[Optional[Tuple[int, int]], ...]


def steps_at(
    pattern: str, pump: str, suffix: str, counts: Sequence[int], mode: str = "search"
) -> List[int]:
    """Steps of one run on ``pump * n + suffix`` for each ``n`` in ``counts``."""
    program = build_program(parse(pattern, ""))
    return [
        run(program, pump * n + suffix, mode=mode, budget=MAX_STEPS_PER_RUN).steps
        for n in counts
    ]


def re_groups(match: "re.Match[str]", group_count: int) -> Groups:
    """Group spans as ``Match.groups`` holds them: ``None`` for an unset group."""
    spans = []
    for index in range(1, group_count + 1):
        span = match.span(index)
        spans.append(None if span == (-1, -1) else span)
    return tuple(spans)


class GrowthTestCase(unittest.TestCase):
    def assert_multiplies(
        self, pattern: str, pump: str, suffix: str, counts: Sequence[int], floor: float
    ) -> None:
        """Every added pump multiplies the steps by at least ``floor``.

        ``counts`` must be consecutive, six of them, the number of points that
        docs/04-theory.md section 9 asks for before calling growth exponential.
        """
        steps = steps_at(pattern, pump, suffix, counts)
        for index in range(len(steps) - 1):
            self.assertGreaterEqual(
                steps[index + 1],
                floor * steps[index],
                "%r: steps %r at n = %r grow by less than %s per pump"
                % (pattern, steps, list(counts), floor),
            )

    def doubling_ratio(
        self, pattern: str, pump: str, suffix: str, n: int, mode: str = "search"
    ) -> float:
        """``steps(2n) / steps(n)``."""
        small, large = steps_at(pattern, pump, suffix, (n, 2 * n), mode)
        return large / small

    def assert_degree(
        self, pattern: str, pump: str, suffix: str, n: int, degree: int
    ) -> None:
        ratio = self.doubling_ratio(pattern, pump, suffix, n)
        self.assertGreaterEqual(ratio, 2 ** (degree - DEGREE_TOLERANCE), pattern)
        self.assertLessEqual(ratio, 2 ** (degree + DEGREE_TOLERANCE), pattern)


class CatastrophicBacktrackingTests(GrowthTestCase):
    """docs/10-experiments.md section 2: exponential rows. Pump ``a`` (or ``x``),
    suffix ``b`` (or ``!``, ``z``), which no path can match, so every path is tried.
    Per-character rates are the fourth root of the measured ratio per four characters.
    """

    def test_nested_plus_with_end_anchor_doubles_per_character(self):
        # Measured 11.6x and 14.7x per four characters: 1.85 and 1.96 per character.
        self.assert_multiplies(r"(a+)+$", "a", "b", range(7, 13), DOUBLING_FLOOR)

    def test_star_over_identical_alternatives_doubles_per_character(self):
        # Measured 14.6x and 19.0x per four characters: 1.96 and 2.09 per character.
        self.assert_multiplies(r"(a|a)*$", "a", "b", range(6, 12), DOUBLING_FLOOR)

    def test_plus_over_one_or_two_characters_grows_like_fibonacci(self):
        self.assert_multiplies(r"(a|aa)+$", "a", "b", range(12, 18), FIBONACCI_FLOOR)

    def test_star_over_star_doubles_per_character(self):
        # Measured 10.6x and 17.3x per four characters: 1.81 and 2.04 per character.
        self.assert_multiplies(r"(a*)*$", "a", "b", range(6, 12), DOUBLING_FLOOR)

    def test_anchored_word_run_with_optional_space_doubles_per_character(self):
        # Measured 11.1x and 20.5x per four characters: 1.82 and 2.13 per character.
        self.assert_multiplies(r"^(\w+\s?)*$", "a", "!", range(8, 14), DOUBLING_FLOOR)

    def test_two_adjacent_plus_loops_inside_plus_double_per_character(self):
        # Measured 17.9x, 18.1x and 17.8x per four characters: about 2.06 per character.
        self.assert_multiplies(r"(?:x+x+)+y", "x", "z", range(7, 13), DOUBLING_FLOOR)

    def test_nested_plus_anchored_at_both_ends_doubles_per_character(self):
        # Measured 22.0x, 12.7x and 14.2x per four characters: 2.17, 1.89 and 1.94.
        self.assert_multiplies(r"^(a+)+$", "a", "b", range(8, 14), DOUBLING_FLOOR)

    def test_non_capturing_nested_plus_doubles_per_character(self):
        # Measured 16.2x, 12.5x and 15.5x per four characters: 2.01, 1.88 and 1.98.
        self.assert_multiplies(r"(?:a+)+$", "a", "b", range(7, 13), DOUBLING_FLOOR)


class PolynomialTests(GrowthTestCase):
    """docs/10-experiments.md section 3, and ``a*a*a*a*$`` from sections 2 and 3."""

    def test_space_run_before_end_anchor_is_quadratic_under_search(self):
        # Measured 3.9x per doubling from n = 400 to 1600 (0.0027 / 0.0007 = 3.86,
        # 0.0105 / 0.0027 = 3.89): degree 2. One walk of length n per start position.
        self.assert_degree(r"\s+$", " ", "x", 160, 2)

    def test_two_dot_stars_around_equals_sign_are_cubic_under_search(self):
        # Measured 7.7x, 8.2x and 8.0x per doubling from n = 200 to 1600: degree 3.
        self.assert_degree(r".*.*=.*", "x", "", 32, 3)

    def test_four_chained_star_loops_grow_faster_than_quadratic(self):
        # The experiment timed a*a*a*a*$ out at n = 200 within 8 s, where the quadratic
        # \s+$ took 0.0003 s, so it is steeper than degree 2. Its exact degree is
        # unmeasured (docs/10-experiments.md section 8).
        ratio = self.doubling_ratio(r"a*a*a*a*$", "a", "b", 9)
        self.assertGreater(ratio, 2 ** (2 + DEGREE_TOLERANCE))

    def test_four_chained_star_loops_grow_no_faster_than_degree_five(self):
        # docs/04-theory.md section 9 predicts degree d + 1, where the chain is the
        # search retry plus four loops, d = 4: degree 5. A count of degree at most 5
        # with nonnegative coefficients at most multiplies by 2 ** 5 when n doubles,
        # where an exponential growing 1.5x per character would multiply by
        # 1.5 ** 9 = 38 from n = 9 to 18.
        ratio = self.doubling_ratio(r"a*a*a*a*$", "a", "b", 9)
        self.assertLessEqual(ratio, 2 ** 5)


class LooksDangerousTests(GrowthTestCase):
    """docs/10-experiments.md section 4. The possessive and atomic rows are not
    reproducible: see the module docstring.
    """

    def test_nested_plus_without_end_anchor_grows_linearly(self):
        # Measured flat at 0.0001 s for n = 14 to 26. Greedy (a+)+ takes every a on
        # the first path from position 0 and reaches MATCH, so no path is retried and
        # the steps are one walk over the input.
        ratio = self.doubling_ratio(r"(a+)+", "a", "b", 200)
        self.assertLessEqual(ratio, LINEAR_CEILING)


class EmptyIterationRuleTests(GrowthTestCase):
    """docs/10-experiments.md section 5.2: the evidence for the empty-iteration rule in
    docs/05-architecture.md section 4.3. Input ``x`` * n + ``b``: no ``a`` anywhere, so
    every inner construct matches only the empty string.

    Path counting for ``(x(a*)*)*$``, compiled by the section 4.3 scheme::

         0 LOOP_INIT 0               outer loop
         1 LOOP_CHECK 0, 0, None, greedy, body 2, exit 18
         2 LOOP_ITER 0
         3 SAVE 0
         4 CHAR x
         5 LOOP_INIT 1               (a*)*
         6 LOOP_CHECK 1, 0, None, greedy, body 7, exit 16
         7 LOOP_ITER 1
         8 SAVE 2
         9 LOOP_INIT 2               a*
        10 LOOP_CHECK 2, 0, None, greedy, body 11, exit 14
        11 LOOP_ITER 2
        12 CHAR a
        13 JMP 10
        14 SAVE 3
        15 JMP 6
        16 SAVE 1
        17 JMP 1
        18 ASSERT DOLLAR
        19 MATCH

    After each ``x``: 6 pushes exit 16 and enters the body. 7 records the position as
    the last iteration start (count 0 is not below min 0). 12 fails on ``x`` or ``b``,
    the inner loop exits through 14 and 15 back to 6, which enters the body again; 7
    now fails, because the position equals the last iteration start, and the
    backtrack resumes at 16. That is the first way past the loop, one empty iteration.
    When everything after it has failed, the exit pushed by the first visit to 6 is
    resumed: the second way, no iteration. Both reach 17 at the same position, and
    they differ only in the state of loops 1 and 2 and in captures, none of which
    affects what follows: both loops are initialised afresh at 5 and 9 before their
    next use, and nothing reads a capture before ``MATCH``. So all later work is done
    twice: two paths per ``x``.

    For ``(xa*)*$`` the body of ``a*`` starts with ``CHAR a``, so it has no empty
    iteration and only one way past. The six wrapped rows replace ``a*`` with
    constructs that match empty, or replace the inner loop with ``(|)``: two
    epsilon-paths with no loop at all.

    Measured per four characters, n = 14 to 18 and 18 to 22, the six exponential rows
    grew 13.3x to 17.9x and 15.3x to 17.1x: 1.91 to 2.06 per character.
    """

    def test_loop_whose_body_always_consumes_grows_at_most_quadratically(self):
        # Measured flat at 0.0001 s for n = 14 to 22, too small to separate linear from
        # quadratic. In search mode every start position walks to the b and fails, one
        # walk per start: degree 2 at most, from the search retry alone, against 2 ** n
        # for the wrapped rows below.
        ratio = self.doubling_ratio(r"(xa*)*$", "x", "b", 80)
        self.assertLessEqual(ratio, 2 ** (2 + DEGREE_TOLERANCE))

    def test_loop_whose_body_always_consumes_is_linear_from_one_start(self):
        # docs/06-test-plan.md section 6.3 lists (xa*)*$ as LINEAR in match mode. From
        # start 0 there is one way past each inner a*, so the run is one walk to the b
        # and one failing $ per outer-loop exit on the way back.
        ratio = self.doubling_ratio(r"(xa*)*$", "x", "b", 200, mode="match")
        self.assertLessEqual(ratio, LINEAR_CEILING)

    def test_inner_star_loop_with_only_empty_iterations_doubles_paths_per_character(self):
        self.assert_multiplies(r"(x(a*)*)*$", "x", "b", range(6, 12), DOUBLING_FLOOR)

    def test_inner_optional_loop_with_only_empty_iterations_doubles_paths_per_character(
        self,
    ):
        self.assert_multiplies(r"(x(a?)*)*$", "x", "b", range(6, 12), DOUBLING_FLOOR)

    def test_lazy_inner_loop_with_only_empty_iterations_doubles_paths_per_character(self):
        self.assert_multiplies(r"(x(a*)*?)*$", "x", "b", range(6, 12), DOUBLING_FLOOR)

    def test_two_empty_alternatives_double_paths_per_character(self):
        self.assert_multiplies(r"(x(|))*$", "x", "b", range(6, 12), DOUBLING_FLOOR)

    def test_inner_loop_over_empty_alternative_doubles_paths_per_character(self):
        self.assert_multiplies(r"(x(a|)*)*$", "x", "b", range(6, 12), DOUBLING_FLOOR)

    def test_mandatory_empty_iteration_still_leaves_two_ways_past_the_loop(self):
        # The first iteration of (a*)+ is below its minimum, so it neither checks nor
        # records the last iteration start. One optional empty iteration is still
        # allowed after it: two ways past the loop, as for (a*)*.
        self.assert_multiplies(r"(x(a*)+)*$", "x", "b", range(6, 12), DOUBLING_FLOOR)


class SuccessWithBlowupTests(GrowthTestCase):
    """docs/10-experiments.md section 6: ``(a+)+b|a*c`` on ``a`` * n + ``c`` matches
    through the right-hand alternative, after the left-hand one has failed through every
    path. Measured 10.1x and 16.9x per four characters: 1.78 and 2.03 per character.
    """

    PATTERN = r"(a+)+b|a*c"
    COUNTS = range(8, 14)

    def test_left_alternative_fails_through_every_path_before_the_right_one_matches(self):
        self.assert_multiplies(self.PATTERN, "a", "c", self.COUNTS, DOUBLING_FLOOR)

    def test_match_through_right_alternative_agrees_with_re(self):
        program = build_program(parse(self.PATTERN, ""))
        for n in self.COUNTS:
            text = "a" * n + "c"
            expected = re.search(self.PATTERN, text)
            with self.subTest(n=n):
                result = run(program, text, mode="search", budget=MAX_STEPS_PER_RUN)
                self.assertIsNotNone(result.match)
                self.assertEqual(result.match.span, expected.span())
                self.assertEqual(result.match.groups, re_groups(expected, 1))


class OtherPatternTests(GrowthTestCase):
    """docs/10-experiments.md section 7."""

    def test_star_over_two_letters_and_their_pair_doubles_per_pump(self):
        # The pump is "ab", which the loop reads as a then b, or as ab: two paths per
        # pump. Measured 16.3x and 15.1x per four pumps: 2.01 and 1.97 per pump.
        self.assert_multiplies(r"(a|b|ab)*$", "ab", "c", range(4, 10), DOUBLING_FLOOR)

    def test_star_over_digit_run_before_literal_dot_doubles_per_character(self):
        # Measured 12.1x and 14.1x per four characters: 1.86 and 1.94 per character.
        self.assert_multiplies(r"(\d+)*\.", "1", "x", range(7, 13), DOUBLING_FLOOR)


if __name__ == "__main__":
    unittest.main()
