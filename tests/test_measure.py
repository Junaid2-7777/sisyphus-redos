"""One run must fit both the individual limit and the remaining total.

The limits come from docs/02-product-spec.md section 9. Small counts below are
hand traces from StepCountTests in test_matcher_semantics.py. A single CHAR
followed by MATCH costs two steps, and a failed CHAR before that costs one more.

The fits and the measurement (docs/05-architecture.md section 5.5, docs/04-theory.md
section 9) are checked as follows:

- ``exponential_fit`` and ``polynomial_fit`` on synthetic step series whose ratios and
  slopes are worked out by hand in the comment beside each one. Each threshold of
  section 9 has a just-inside and a just-outside case. A ratio threshold can be met
  exactly with integer counts (1536 / 1024 is 1.5); a slope threshold cannot, since
  ``2 ** 1.6`` is irrational, so those cases sit one millionth inside and outside, and
  each fixture first checks that its own slopes are where the comment says.
- ``measure`` on real programs. Expected values come from the reference matcher
  ``sisyphus.matcher.run`` (independent of the analysis), fed through
  ``spec_measurement`` below: a direct transcription of the series and stopping rules
  of section 5.5 that shares no code with ``sisyphus.measure``. Where a value is simple
  enough, it is also worked out by hand.
"""

from __future__ import annotations

import math
import re
import unittest
from itertools import permutations
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple
from unittest import mock

from sisyphus import limits
from sisyphus.ambiguity import EdaFinding, analyse
from sisyphus.automaton import build_automaton
from sisyphus.matcher import BudgetExceeded, run
from sisyphus.measure import (
    Measurement,
    Point,
    StepBudget,
    exponential_fit,
    measure,
    polynomial_fit,
    steep_exponential_fit,
)
from sisyphus.parser import parse
from sisyphus.program import Program, build_program
from sisyphus.witness import Candidate


def small_budget(total: int = 5) -> StepBudget:
    with mock.patch.multiple(limits, MAX_STEPS_PER_RUN=3, MAX_TOTAL_STEPS=total):
        return StepBudget()


class StepBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.budget = small_budget()

    def test_run_one_below_limit_leaves_a_full_run(self) -> None:
        self.assertTrue(self.budget.try_spend(2))
        self.assertEqual(self.budget.allowance, 3)

    def test_run_at_limit_leaves_only_the_remainder(self) -> None:
        self.assertTrue(self.budget.try_spend(3))
        self.assertEqual(self.budget.allowance, 2)

    def test_run_one_over_limit_is_refused_without_taking_steps(self) -> None:
        self.assertFalse(self.budget.try_spend(4))
        self.assertTrue(self.budget.try_spend(3))
        self.assertTrue(self.budget.try_spend(2))

    def test_one_step_left_can_be_spent_only_once(self) -> None:
        self.assertTrue(self.budget.try_spend(2))
        self.assertTrue(self.budget.try_spend(2))
        self.assertEqual(self.budget.allowance, 1)
        self.assertTrue(self.budget.try_spend(1))
        self.assertEqual(self.budget.allowance, 0)
        self.assertFalse(self.budget.try_spend(1))

    def test_one_over_total_is_refused_even_within_run_limit(self) -> None:
        self.assertTrue(self.budget.try_spend(3))
        self.assertFalse(self.budget.try_spend(3))
        self.assertEqual(self.budget.allowance, 2)

    def test_nonpositive_request_cannot_make_progress_or_restore_steps(self) -> None:
        self.assertTrue(self.budget.try_spend(3))
        self.assertFalse(self.budget.try_spend(-1))
        self.assertFalse(self.budget.try_spend(0))
        self.assertEqual(self.budget.allowance, 2)

    def test_total_can_be_smaller_than_the_first_run_limit(self) -> None:
        other = small_budget(total=1)
        self.assertEqual(other.allowance, 1)
        self.assertTrue(other.try_spend(1))
        self.assertEqual(other.allowance, 0)
        self.assertEqual(self.budget.allowance, 3)

    def test_refusals_do_not_affect_valid_charges_in_any_order(self) -> None:
        # Only 2 and 3 fit individually, and together they use exactly 5 steps.
        for order in permutations((-1, 0, 2, 3, 4)):
            with self.subTest(order=order):
                budget = small_budget()
                for steps in order:
                    self.assertEqual(budget.try_spend(steps), steps in (2, 3))
                self.assertEqual(budget.allowance, 0)

    def test_published_total_covers_ten_full_runs(self) -> None:
        # Product spec section 9 allows 5,000,000 steps in lots of up to 500,000.
        budget = StepBudget()
        for _ in range(10):
            self.assertEqual(budget.allowance, 500_000)
            self.assertTrue(budget.try_spend(500_000))
        self.assertEqual(budget.allowance, 0)
        self.assertFalse(budget.try_spend(1))


# ---------------------------------------------------------------------------------
# Synthetic series for the two pure fits.


def consecutive(steps: Sequence[float]) -> Tuple[Point, ...]:
    """Points at n = 1, 2, 3, ... with a one-character pump and nothing around it."""
    return tuple(Point(n, n, s) for n, s in enumerate(steps, start=1))


def doubling(steps: Sequence[float]) -> Tuple[Point, ...]:
    """Points at n = 1, 2, 4, ... with a one-character pump and nothing around it, so
    the length doubles too and a slope is log2 of the ratio of counts."""
    return tuple(Point(2 ** k, 2 ** k, s) for k, s in enumerate(steps))


def with_slopes(first: int, slopes: Sequence[float]) -> List[int]:
    """Integer counts whose successive log2 ratios are ``slopes`` to about 1e-9: the
    first count is large, so rounding to an integer moves a slope by less than that."""
    steps = [first]
    for slope in slopes:
        steps.append(round(steps[-1] * 2 ** slope))
    return steps


class ExponentialFitTests(unittest.TestCase):
    def test_exact_doubling_gives_ratio_two(self) -> None:
        # 2, 4, ..., 4096: every ratio is exactly 2 and the last count is >= 1000.
        fitted = exponential_fit(consecutive([2 ** n for n in range(1, 13)]))
        self.assertIsNotNone(fitted)
        self.assertAlmostEqual(fitted, 2.0, places=12)

    def test_only_the_last_six_points_count(self) -> None:
        # The first ratio is 1, outside the floor, but it is not among the last five,
        # which are all 2.
        fitted = exponential_fit(consecutive([1000, 1000, 2000, 4000, 8000, 16000, 32000]))
        self.assertIsNotNone(fitted)
        self.assertAlmostEqual(fitted, 2.0, places=12)

    def test_ratio_of_exactly_one_and_a_half_is_inside_the_floor(self) -> None:
        # Ratios 1.5, 2.25, 2.25, 2.25, 2.25, all exact in binary. The geometric mean
        # telescopes to (39366 / 1024) ** (1/5), about 2.0747, above 1.9.
        steps = [1024, 1536, 3456, 7776, 17496, 39366]
        fitted = exponential_fit(consecutive(steps))
        self.assertIsNotNone(fitted)
        self.assertAlmostEqual(fitted, (39366 / 1024) ** 0.2, places=9)

    def test_one_ratio_just_under_one_and_a_half_fails(self) -> None:
        # Ratios 1.4995, 3, 3, 3, 3: the mean (242919 / 2000) ** (1/5), about 2.61, and
        # the last count are fine, so only the 1.5 floor rejects it.
        self.assertIsNone(exponential_fit(consecutive([2000, 2999, 8997, 26991, 80973, 242919])))
        # The same series with the first ratio exactly 1.5 passes.
        self.assertIsNotNone(
            exponential_fit(consecutive([2000, 3000, 9000, 27000, 81000, 243000]))
        )

    def test_geometric_mean_just_above_one_point_nine_passes(self) -> None:
        # 1.9 ** 5 * 100000 is exactly 2476099, so ending at 2476100 puts the mean
        # about 1.5e-7 above 1.9. Every ratio is 1.9 or a hair above it.
        steps = [100000, 190000, 361000, 685900, 1303210, 2476100]
        fitted = exponential_fit(consecutive(steps))
        self.assertIsNotNone(fitted)
        self.assertAlmostEqual(fitted, (2476100 / 100000) ** 0.2, places=9)

    def test_geometric_mean_just_below_one_point_nine_fails(self) -> None:
        # Ending at 2476098 puts the mean about 1.5e-7 below 1.9; every ratio is still
        # above 1.5 and the last count above 1000.
        steps = [100000, 190000, 361000, 685900, 1303210, 2476098]
        self.assertIsNone(exponential_fit(consecutive(steps)))

    def test_constant_ratio_one_point_six_fails_the_mean(self) -> None:
        # 3125 * 1.6 ** k for k = 0..5, all integers: every ratio 1.6 passes the floor,
        # but the mean 1.6 is under 1.9.
        self.assertIsNone(exponential_fit(consecutive([3125, 5000, 8000, 12800, 20480, 32768])))

    def test_last_point_of_exactly_one_thousand_passes(self) -> None:
        # Ratios 2, 2, 2, 2, 1000/512 = 1.953; mean (1000 / 32) ** (1/5), about 1.99.
        fitted = exponential_fit(consecutive([32, 64, 128, 256, 512, 1000]))
        self.assertIsNotNone(fitted)
        self.assertAlmostEqual(fitted, (1000 / 32) ** 0.2, places=9)

    def test_last_point_of_nine_hundred_ninety_nine_fails(self) -> None:
        # Same shape, mean still about 1.99, but the last count is under 1000.
        self.assertIsNone(exponential_fit(consecutive([32, 64, 128, 256, 512, 999])))

    def test_last_ratio_under_one_point_nine_fails(self) -> None:
        # Ratios 2.2, 2.2, 2.0, 1.9, 1.86 (all exact on these integers): every one at
        # least 1.5, the mean about 2.03, the last two within 5% of each other, but
        # the last is under 1.9. A polynomial's ratios keep falling; an exponential's
        # settle at 1.9 or more (docs/04-theory.md section 9).
        steps = [100000, 220000, 484000, 968000, 1839200, 3420912]
        ratios = [b / a for a, b in zip(steps, steps[1:])]
        for got, wanted in zip(ratios, (2.2, 2.2, 2.0, 1.9, 1.86)):
            self.assertAlmostEqual(got, wanted, places=12)
        self.assertIsNone(exponential_fit(consecutive(steps)))

    def test_last_two_ratios_must_agree_within_five_percent(self) -> None:
        # Ratios 2, 2, 2, 4, then 4 * 1.049 or 4 * 1.051: only the agreement of the
        # last two decides.
        base = [1000, 2000, 4000, 8000, 32000]
        self.assertIsNotNone(exponential_fit(consecutive(base + [32000 * 4.196])))
        self.assertIsNone(exponential_fit(consecutive(base + [32000 * 4.204])))
        # And falling by more than 5%: 4 then 3.7.
        self.assertIsNone(exponential_fit(consecutive(base + [32000 * 3.7])))

    def test_regression_fifth_power_is_not_exponential(self) -> None:
        # Found by the M4 review: L ** 5 at L = 3, 5, ..., 13 (a two-character pump)
        # has ratios (5/3) ** 5 = 12.9, 5.38, 3.46, 2.71, 2.31: all above 1.5, mean
        # above 1.9, last count 371,293. Only the agreement rule rejects it: 2.31 is
        # 15% below 2.71.
        steps = [length ** 5 for length in (3, 5, 7, 9, 11, 13)]
        points = tuple(Point(n, 2 * n + 1, s) for n, s in enumerate(steps, start=1))
        self.assertIsNone(exponential_fit(points))

    def test_five_points_are_too_few(self) -> None:
        # Doubling up to 16384, but only four ratios.
        self.assertIsNone(exponential_fit(consecutive([1024, 2048, 4096, 8192, 16384])))

    def test_no_points(self) -> None:
        self.assertIsNone(exponential_fit(()))


class SteepFitTests(unittest.TestCase):
    """Open question T14, decided (b): a series the per-run limit stopped may be
    confirmed on fewer than six points if its ratios are steep and settled."""

    def test_three_points_are_enough(self) -> None:
        fitted = steep_exponential_fit(consecutive([100, 1000, 10000]))
        self.assertAlmostEqual(fitted, 10.0, places=12)

    def test_two_points_are_too_few(self) -> None:
        self.assertIsNone(steep_exponential_fit(consecutive([1000, 10000])))

    def test_every_ratio_must_reach_one_point_nine(self) -> None:
        # Ratios 1.9, 1.9 pass; 1.89, 1.89 fail (both exact on these values).
        self.assertIsNotNone(steep_exponential_fit(consecutive([1000, 1900, 3610])))
        self.assertIsNone(steep_exponential_fit(consecutive([1000, 1890, 3572.1])))

    def test_last_two_ratios_agree_within_five_percent(self) -> None:
        # Ratios 10 then 10.49 (4.9% apart) pass; 10 then 10.51 fail.
        self.assertIsNotNone(steep_exponential_fit(consecutive([100, 1000, 10490])))
        self.assertIsNone(steep_exponential_fit(consecutive([100, 1000, 10510])))

    def test_last_count_at_least_one_thousand(self) -> None:
        self.assertIsNotNone(steep_exponential_fit(consecutive([10, 100, 1000])))
        self.assertIsNone(steep_exponential_fit(consecutive([10, 100, 999])))

    def test_only_the_last_six_points_count(self) -> None:
        # The first ratio, 1.2, is outside the window; the five inside are all 10.
        steps = [5, 6, 60, 600, 6000, 60000, 600000]
        fitted = steep_exponential_fit(consecutive(steps))
        self.assertAlmostEqual(fitted, 10.0, places=9)

    def test_fifth_power_is_not_steep(self) -> None:
        # L ** 5 at L = 3, 5, 7: ratios 12.86 then 5.38, far from agreeing.
        points = tuple(Point(n, 2 * n + 1, (2 * n + 1) ** 5) for n in (1, 2, 3))
        self.assertIsNone(steep_exponential_fit(points))


class PolynomialFitTests(unittest.TestCase):
    def assert_fit(self, points: Sequence[Point], degree: int, last_slope: float) -> None:
        fitted = polynomial_fit(points)
        self.assertIsNotNone(fitted)
        self.assertEqual(fitted[0], degree)
        self.assertAlmostEqual(fitted[1], last_slope, delta=1e-8)

    def assert_slopes(self, steps: Sequence[float], slopes: Sequence[float]) -> None:
        # Checks the fixture, not the code: its slopes are where its comment says.
        actual = [math.log2(b / a) for a, b in zip(steps, steps[1:])]
        for got, wanted in zip(actual, slopes):
            self.assertAlmostEqual(got, wanted, delta=1e-8)

    def test_quadratic(self) -> None:
        # 1000 * n ** 2 at n = 1, 2, 4, 8: every slope log2(4) = 2 exactly.
        self.assert_fit(doubling([1000, 4000, 16000, 64000]), 2, 2.0)

    def test_cubic(self) -> None:
        # 1000 * n ** 3: every slope log2(8) = 3.
        self.assert_fit(doubling([1000, 8000, 64000, 512000]), 3, 3.0)

    def test_linear_fails_the_slope_floor(self) -> None:
        # 1000 * n: every slope is 1, under 1.6.
        self.assertIsNone(polynomial_fit(doubling([1000, 2000, 4000, 8000, 16000])))

    def test_small_values_never_decide(self) -> None:
        # Noisy counts, all under 1000. The last two slopes, log2(600/150) = 2 and
        # log2(999/600) = 0.74, would fail anyway; a quadratic under 1000 must too.
        self.assertIsNone(polynomial_fit(doubling([7, 3, 40, 150, 600, 999])))
        self.assertIsNone(polynomial_fit(doubling([3, 12, 48, 192, 768])))

    def test_slopes_are_taken_over_the_length_not_n(self) -> None:
        # A 999-character prefix: n = 1, 1001, 3001 give lengths 1000, 2000, 4000.
        # Counts quadruple per doubling of the length, slope 2. Over n the last slope
        # would be log(4) / log(3001 / 1001), about 1.26, under 1.6.
        points = (Point(1, 1000, 1000), Point(1001, 2000, 4000), Point(3001, 4000, 16000))
        self.assert_fit(points, 2, 2.0)

    def test_early_noise_below_one_thousand_does_not_matter(self) -> None:
        # Only the last two slopes are compared: both 2.
        self.assert_fit(doubling([50, 10, 1000, 4000, 16000]), 2, 2.0)

    def test_three_points_from_one_thousand_are_enough(self) -> None:
        self.assert_fit(doubling([1000, 4000, 16000]), 2, 2.0)

    def test_two_points_from_one_thousand_are_too_few(self) -> None:
        self.assertIsNone(polynomial_fit(doubling([999, 4000, 16000])))
        self.assertIsNone(polynomial_fit(doubling([1000, 4000])))
        self.assertIsNone(polynomial_fit(()))

    def test_last_two_slopes_just_within_three_tenths(self) -> None:
        # Slopes 2.3 - 1e-6 then 2, and 1.7 + 1e-6 then 2: both differ by just under
        # 0.3. Degree is round(2.0) = 2.
        for slopes in ((2.3 - 1e-6, 2.0), (1.7 + 1e-6, 2.0)):
            with self.subTest(slopes=slopes):
                steps = with_slopes(2 ** 30, slopes)
                self.assert_slopes(steps, slopes)
                self.assert_fit(doubling(steps), 2, 2.0)

    def test_last_two_slopes_just_beyond_three_tenths(self) -> None:
        for slopes in ((2.3 + 1e-6, 2.0), (1.7 - 1e-6, 2.0)):
            with self.subTest(slopes=slopes):
                steps = with_slopes(2 ** 30, slopes)
                self.assert_slopes(steps, slopes)
                self.assertIsNone(polynomial_fit(doubling(steps)))

    def test_last_slope_just_above_one_point_six(self) -> None:
        # Slopes 1.6 + 1e-6 twice; the degree rounds 1.6 to 2.
        slopes = (1.6 + 1e-6, 1.6 + 1e-6)
        steps = with_slopes(2 ** 30, slopes)
        self.assert_slopes(steps, slopes)
        self.assert_fit(doubling(steps), 2, 1.6 + 1e-6)

    def test_last_slope_just_below_one_point_six(self) -> None:
        slopes = (1.6 - 1e-6, 1.6 - 1e-6)
        steps = with_slopes(2 ** 30, slopes)
        self.assert_slopes(steps, slopes)
        self.assertIsNone(polynomial_fit(doubling(steps)))

    def test_degree_rounds_a_half_upward(self) -> None:
        # SPEC: no integer counts have a slope of exactly 2.5, since 2 ** 2.5 is
        # irrational, so these counts are floats: 2**20, 2**22.5, 2**25. On CPython
        # math.log2 of each ratio is exactly 2.5 (checked first). Halves go up, so the
        # degree is 3, where Python's round() would give 2.
        steps = [2.0 ** 20, 2.0 ** 22.5, 2.0 ** 25]
        self.assertEqual([math.log2(b / a) for a, b in zip(steps, steps[1:])], [2.5, 2.5])
        self.assert_fit(doubling(steps), 3, 2.5)

    def test_degree_rounds_below_a_half_downward(self) -> None:
        slopes = (2.4, 2.4)
        steps = with_slopes(2 ** 30, slopes)
        self.assert_fit(doubling(steps), 2, 2.4)


# ---------------------------------------------------------------------------------
# measure() on real programs.

# docs/05-architecture.md section 5.5: the exponential series tries n = 1 to 40.
EXPONENTIAL_PUMPS = 40


class Expected(NamedTuple):
    kind: str
    ratio: Optional[float]
    degree: Optional[int]
    points: Tuple[Tuple[int, int, int], ...]
    reason: Optional[str]


def spec_exponential(steps: Sequence[int]) -> Optional[float]:
    """docs/04-theory.md section 9, exponential rule, on the last six counts."""
    if len(steps) < 6:
        return None
    last = steps[-6:]
    ratios = [b / a for a, b in zip(last, last[1:])]
    # The product of the five ratios telescopes to last[-1] / last[0].
    mean = (last[-1] / last[0]) ** 0.2
    settled = ratios[-1] >= 1.9 and abs(ratios[-1] / ratios[-2] - 1) <= 0.05
    if min(ratios) >= 1.5 and mean >= 1.9 and last[-1] >= 1000 and settled:
        return mean
    return None


def spec_steep(steps: Sequence[int]) -> Optional[float]:
    """docs/04-theory.md section 9, steep rule (T14 (b)), on the series a per-run stop
    ended: the last six counts or fewer, at least three; every ratio at least 1.9; the
    last two within 5%; the last count at least 1000. Returns the geometric mean."""
    last = list(steps[-6:])
    if len(last) < 3 or last[-1] < 1000:
        return None
    ratios = [b / a for a, b in zip(last, last[1:])]
    if min(ratios) < 1.9 or abs(ratios[-1] / ratios[-2] - 1) > 0.05:
        return None
    return (last[-1] / last[0]) ** (1 / len(ratios))


def slope(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> float:
    """docs/04-theory.md section 9: log(s_b / s_a) / log(L_b / L_a) over (n, L, s)."""
    return math.log(b[2] / a[2]) / math.log(b[1] / a[1])


def spec_polynomial(series: Sequence[Tuple[int, int, int]]) -> Optional[Tuple[int, float]]:
    """docs/04-theory.md section 9, polynomial rule, on (n, length, steps) triples."""
    if sum(1 for _, _, s in series if s >= 1000) < 3:
        return None
    slopes = [slope(a, b) for a, b in zip(series, series[1:])]
    if abs(slopes[-1] - slopes[-2]) <= 0.3 and slopes[-1] >= 1.6:
        return math.floor(slopes[-1] + 0.5), slopes[-1]
    return None


def next_pump_count(n: int) -> int:
    """docs/05-architecture.md section 5.5: 1, 2, 3, 5, 8, 12, 17, ..."""
    return max(n + 1, math.ceil(math.sqrt(2) * n))


def spec_measurement(
    program: Program, mode: str, prefix: str, pump: str, suffix: str, exponential: bool
) -> Expected:
    """docs/05-architecture.md section 5.5, step by step, with the reference matcher.
    Reads the limits when called, so a patch applies to it as to the code."""
    per_run = limits.MAX_STEPS_PER_RUN
    remaining = limits.MAX_TOTAL_STEPS
    made: Dict[int, int] = {}

    def length(n: int) -> int:
        return len(prefix) + len(pump) * n + len(suffix)

    def attempt(n: int) -> Tuple[Optional[int], bool]:
        """Steps of one run, or None if stopped, and whether the total ran out."""
        nonlocal remaining
        allowance = min(per_run, remaining)
        try:
            steps = run(program, prefix + pump * n + suffix, mode, allowance).steps
        except BudgetExceeded:
            remaining -= allowance
            return None, allowance < per_run
        remaining -= steps
        return steps, False

    series: List[Tuple[int, int, int]] = []
    if exponential:
        for n in range(1, EXPONENTIAL_PUMPS + 1):
            if length(n) > limits.MAX_ATTACK_LENGTH:
                break
            steps, ran_out = attempt(n)
            if steps is None:
                if ran_out:
                    return Expected("not confirmed", None, None, tuple(series), "measurement budget")
                ratio = spec_steep([s for _, _, s in series])
                if ratio is not None:
                    return Expected("exponential", ratio, None, tuple(series), None)
                break
            made[n] = steps
            series.append((n, length(n), steps))
            ratio = spec_exponential([s for _, _, s in series])
            if ratio is not None:
                return Expected("exponential", ratio, None, tuple(series), None)

    series = []
    n = 1
    stopped = False
    while length(n) <= limits.MAX_ATTACK_LENGTH:
        if n in made:
            steps = made[n]
        else:
            steps, ran_out = attempt(n)
            if steps is None:
                if ran_out:
                    return Expected("not confirmed", None, None, tuple(series), "measurement budget")
                stopped = True
                break
        series.append((n, length(n), steps))
        large = [point for point in series if point[2] >= 1000]
        if len(large) >= 3 and all(
            slope(a, b) < 1.6 - 0.3 for a, b in zip(large[-3:], large[-2:])
        ):
            break
        n = next_pump_count(n)
    fitted = spec_polynomial(series)
    if fitted is not None:
        return Expected("polynomial", None, fitted[0], tuple(series), None)
    # SPEC: "the last slope between points of at least 1000 steps" read as the slope
    # between the last two points that each took at least 1000 steps.
    large = [point for point in series if point[2] >= 1000]
    if stopped and len(large) >= 2 and slope(large[-2], large[-1]) >= 1.6:
        return Expected("not confirmed", None, None, tuple(series), "measurement budget")
    return Expected("not confirmed", None, None, tuple(series), "no growth")


def first_finding(pattern: str, mode: str, kind: str):
    """The first EDA or IDA finding of ``pattern``'s automaton in ``mode``."""
    automaton = build_automaton(build_program(parse(pattern), analysis=True), mode)
    found = analyse(automaton)
    findings = found.eda if kind == "eda" else found.ida
    assert findings, "fixture: %r has no %s finding" % (pattern, kind)
    return findings[0]


class MeasureTests(unittest.TestCase):
    """Fixtures: (a+)+$ has one EDA finding and \\s+$ in search mode one IDA finding
    (tests/test_ambiguity.py checks both classes)."""

    def measure_case(
        self, pattern: str, mode: str, prefix: str, pump: str, suffix: str, finding
    ) -> Tuple[Measurement, Expected]:
        program = build_program(parse(pattern))
        candidate = Candidate(prefix, pump, suffix, finding, True)
        got = measure(program, mode, candidate, StepBudget())
        expected = spec_measurement(
            program, mode, prefix, pump, suffix, isinstance(finding, EdaFinding)
        )
        return got, expected

    def assert_same(self, got: Measurement, expected: Expected) -> None:
        self.assertEqual(got.kind, expected.kind)
        self.assertEqual(got.reason, expected.reason)
        if expected.kind == "exponential":
            self.assertAlmostEqual(got.ratio, expected.ratio, places=9)
        if expected.kind == "polynomial":
            self.assertEqual(got.degree, expected.degree)
        if expected.kind != "not confirmed":
            # SPEC: "the points of the series that decided it" read as the whole series:
            # n = 1, 2, 3, ... for an exponential, n = 1, 2, 4, ... for a polynomial.
            self.assertEqual(
                [(p.n, p.length, p.steps) for p in got.points], list(expected.points)
            )

    def test_nested_plus_with_end_anchor_is_exponential(self) -> None:
        eda = first_finding("(a+)+$", "search", "eda")
        got, expected = self.measure_case("(a+)+$", "search", "", "a", "!", eda)
        # The oracle itself must find it exponential, or the case proves nothing.
        self.assertEqual(expected.kind, "exponential")
        self.assert_same(got, expected)
        self.assertGreaterEqual(got.ratio, 1.9)
        # The attack strings are real non-matching inputs, by CPython's re.
        for point in got.points:
            self.assertIsNone(re.search("(a+)+$", "a" * point.n + "!"))

    def test_trailing_whitespace_in_search_mode_is_quadratic(self) -> None:
        # search retries at each of the n start positions and \s+ scans the rest of
        # the spaces from each: about n * n / 2 steps, so degree 2.
        ida = first_finding("\\s+$", "search", "ida")
        got, expected = self.measure_case("\\s+$", "search", "", " ", "x", ida)
        self.assertEqual(expected, expected._replace(kind="polynomial", degree=2))
        self.assert_same(got, expected)
        self.assertEqual(got.degree, 2)

    def test_pattern_that_never_grows_is_not_confirmed(self) -> None:
        # 'b' on a run of 'a's: each start position fails on its first character, so
        # the count is linear in n. Ratios (n + 2) / (n + 1) are under 1.5 and slopes
        # tend to 1, under 1.6. Both series run for an EDA finding.
        eda = first_finding("(a+)+$", "search", "eda")
        program = build_program(parse("b"))
        got = measure(program, "search", Candidate("", "a", "", eda, True), StepBudget())
        self.assertEqual(got.kind, "not confirmed")
        self.assertEqual(got.reason, "no growth")
        self.assertIsNone(got.ratio)
        self.assertIsNone(got.degree)

    def test_flat_series_stops_early(self) -> None:
        # docs/05-architecture.md section 5.5: the polynomial series stops, with no
        # growth, once the last two slopes between points of at least 1000 steps are
        # both below 1.3 (= 1.6 - 0.3). 'b' on n 'a's costs about 4n + c steps, so the
        # slopes are near 1 from the start and the series ends far below the per-run
        # limit. The slopes below are computed here from the points, not taken from
        # the code.
        eda = first_finding("(a+)+$", "search", "eda")
        program = build_program(parse("b"))
        got = measure(program, "search", Candidate("", "a", "", eda, True), StepBudget())
        large = [(p.n, p.length, p.steps) for p in got.points if p.steps >= 1000]
        self.assertGreaterEqual(len(large), 3)
        self.assertLess(slope(large[-3], large[-2]), 1.3)
        self.assertLess(slope(large[-2], large[-1]), 1.3)
        # It stopped at the first point where both were below 1.3.
        if len(large) >= 4:
            self.assertFalse(slope(large[-4], large[-3]) < 1.3)
        self.assertLess(got.points[-1].steps, limits.MAX_STEPS_PER_RUN // 10)
        self.assertEqual(got.reason, "no growth")

    def test_ida_candidate_never_runs_the_exponential_series(self) -> None:
        # (a+)+$ grows exponentially, but a candidate from an IDA finding is measured
        # only at doubling n (theory section 9: IDA alone is never exponential).
        ida = first_finding("\\s+$", "search", "ida")
        got, expected = self.measure_case("(a+)+$", "search", "", "a", "!", ida)
        self.assertNotEqual(got.kind, "exponential")
        self.assert_same(got, expected)
        # The counts roughly double per pump, so the per-run limit stops the series
        # within a few points while the slope is far above 1.6: growth was seen but
        # not for long enough, which section 5.5 calls a measurement budget.
        self.assertEqual(got.reason, "measurement budget")

    def test_total_exactly_enough_for_the_exponential_series(self) -> None:
        eda = first_finding("(a+)+$", "search", "eda")
        program = build_program(parse("(a+)+$"))
        free = spec_measurement(program, "search", "", "a", "!", True)
        needed = sum(steps for _, _, steps in free.points)
        candidate = Candidate("", "a", "!", eda, True)
        with mock.patch.object(limits, "MAX_TOTAL_STEPS", needed):
            got = measure(program, "search", candidate, StepBudget())
        self.assert_same(got, free)
        with mock.patch.object(limits, "MAX_TOTAL_STEPS", needed - 1):
            got = measure(program, "search", candidate, StepBudget())
        # The last run gets one step less than it needs, an allowance under the
        # per-run limit: the total ran out.
        self.assertEqual(got.kind, "not confirmed")
        self.assertEqual(got.reason, "measurement budget")

    def test_tiny_total_is_a_measurement_budget(self) -> None:
        # Hand argument: a polynomial needs three counts of at least 1000, 3000 steps,
        # so a total of 1000 runs out first, on a run allowed fewer than 500,000 steps.
        ida = first_finding("\\s+$", "search", "ida")
        program = build_program(parse("\\s+$"))
        with mock.patch.object(limits, "MAX_TOTAL_STEPS", 1000):
            got = measure(program, "search", Candidate("", " ", "x", ida, True), StepBudget())
        self.assertEqual(got.kind, "not confirmed")
        self.assertEqual(got.reason, "measurement budget")

    def test_attack_length_limit_ends_the_polynomial_series(self) -> None:
        # The string for n is n spaces and 'x', n + 1 characters. The pump counts run
        # 1, 2, 3, 5, 8, 12, 17, 25, 36, 51, 73, 104, 148, 210, 297 (by hand from
        # max(n + 1, ceil(sqrt(2) * n))). A limit of 211 allows n = 210; one of 210
        # stops at n = 148.
        ida = first_finding("\\s+$", "search", "ida")
        for limit, last_n in ((211, 210), (210, 148)):
            with self.subTest(limit=limit):
                with mock.patch.object(limits, "MAX_ATTACK_LENGTH", limit):
                    got, expected = self.measure_case("\\s+$", "search", "", " ", "x", ida)
                self.assertEqual(expected.points[-1][0], last_n)
                self.assert_same(got, expected)
                self.assertEqual(max(p.n for p in got.points), last_n)

    def test_attack_length_limit_ends_the_exponential_series(self) -> None:
        eda = first_finding("(a+)+$", "search", "eda")
        program = build_program(parse("(a+)+$"))
        deciding = spec_measurement(program, "search", "", "a", "!", True).points[-1]
        # The deciding string has deciding[1] characters: allowed at that limit, not
        # one below it.
        with mock.patch.object(limits, "MAX_ATTACK_LENGTH", deciding[1]):
            got, expected = self.measure_case("(a+)+$", "search", "", "a", "!", eda)
        self.assertEqual(got.kind, "exponential")
        self.assert_same(got, expected)
        with mock.patch.object(limits, "MAX_ATTACK_LENGTH", deciding[1] - 1):
            got, expected = self.measure_case("(a+)+$", "search", "", "a", "!", eda)
        self.assertNotEqual(got.kind, "exponential")
        self.assert_same(got, expected)


if __name__ == "__main__":
    unittest.main()
