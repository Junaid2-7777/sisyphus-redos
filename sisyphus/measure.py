"""Candidate attack string -> a measured growth class, from the reference matcher.

Invariant: a measurement says "exponential" or "polynomial" only when the step counts
the reference matcher actually took, on the exact program, fit the rules of
docs/04-theory.md section 9. Nothing here looks at the shape of the pattern; that is
why a vulnerability verdict is a measurement and not a guess. The fitting rules are pure
functions of the points, so they are tested on synthetic series as well as real ones.

Each run must fit both its own step limit and the unspent total for one pattern
(``StepBudget``). The series are bounded by ``EXPONENTIAL_PUMPS``, by
``MAX_ATTACK_LENGTH`` and by the step budget, so measurement ends on any candidate.
"""

from __future__ import annotations

import math
from typing import Dict, List, NamedTuple, Optional, Sequence, Tuple

from sisyphus import limits, matcher
from sisyphus.ambiguity import EdaFinding
from sisyphus.program import Program
from sisyphus.witness import Candidate

EXPONENTIAL = "exponential"
POLYNOMIAL = "polynomial"
NOT_CONFIRMED = "not confirmed"

NO_GROWTH = "no growth"
MEASUREMENT_BUDGET = "measurement budget"

# The rules of docs/04-theory.md section 9 (open question T6).
EXPONENTIAL_POINTS = 6
SMALLEST_RATIO = 1.5
SMALLEST_MEAN_RATIO = 1.9
# The last two ratios must agree this closely, relative to the earlier one, and the
# last must be at least SMALLEST_MEAN_RATIO: an exponential's ratios settle, a
# polynomial's keep falling.
RATIO_AGREEMENT = 0.05
# A series the per-run limit stopped needs only this many points (T14).
STEEP_POINTS = 3
FEWEST_STEPS = 1000
POLYNOMIAL_POINTS = 3
SLOPE_AGREEMENT = 0.3
SMALLEST_SLOPE = 1.6
# A series that keeps a ratio of 1.5 passes MAX_STEPS_PER_RUN long before this many
# pumps (1.5 ** 40 is about 11 million), so stopping here loses no exponential.
EXPONENTIAL_PUMPS = 40


class StepBudget:
    """Account for one run at a time. Only a positive charge can succeed."""

    def __init__(self, per_run: Optional[int] = None) -> None:
        self.per_run = limits.MAX_STEPS_PER_RUN if per_run is None else per_run
        self._remaining = limits.MAX_TOTAL_STEPS

    @property
    def allowance(self) -> int:
        """Return the most steps available to the next run."""
        return min(self.per_run, self._remaining)

    def try_spend(self, steps: int) -> bool:
        """Charge one run in full or refuse it without changing the balance."""
        if not 0 < steps <= self.allowance:
            return False
        self._remaining -= steps
        return True


class Point(NamedTuple):
    n: int
    length: int
    steps: int


class Measurement(NamedTuple):
    kind: str
    ratio: Optional[float]
    degree: Optional[int]
    points: Tuple[Point, ...]
    reason: Optional[str]
    # True if the pattern's total ran out: no later candidate can be measured.
    out_of_total: bool = False


def exponential_fit(points: Sequence[Point]) -> Optional[float]:
    """The geometric mean of the last five ratios, if the last six points (consecutive
    ``n``) pass the exponential rule; otherwise None. Without the last two conditions,
    a polynomial of degree 4 or 5 passes at small ``n``: ``L ** 5`` for ``L = 3, 5,
    ..., 13`` has every ratio above 2 but they fall from 12.9 to 2.31."""
    if len(points) < EXPONENTIAL_POINTS:
        return None
    last = points[-EXPONENTIAL_POINTS:]
    if last[-1].steps < FEWEST_STEPS or any(point.steps <= 0 for point in last):
        return None
    ratios = [after.steps / before.steps for before, after in zip(last, last[1:])]
    if any(ratio < SMALLEST_RATIO for ratio in ratios):
        return None
    mean = math.exp(sum(math.log(ratio) for ratio in ratios) / len(ratios))
    if mean < SMALLEST_MEAN_RATIO or ratios[-1] < SMALLEST_MEAN_RATIO:
        return None
    if abs(ratios[-1] / ratios[-2] - 1) > RATIO_AGREEMENT:
        return None
    return mean


def steep_exponential_fit(points: Sequence[Point]) -> Optional[float]:
    """For a series the per-run limit stopped (open question T14, decided (b)): the
    geometric mean of the ratios among the last six points, if there are at least
    ``STEEP_POINTS``, the last has at least ``FEWEST_STEPS`` steps, every ratio is at
    least ``SMALLEST_MEAN_RATIO`` and the last two agree within ``RATIO_AGREEMENT``;
    otherwise None. A pump reads both cycles of the finding, so ``(a|a|a)+$`` grows
    about 9x per pump and reaches the per-run limit after four points."""
    last = points[-EXPONENTIAL_POINTS:]
    if len(last) < STEEP_POINTS or last[-1].steps < FEWEST_STEPS:
        return None
    if any(point.steps <= 0 for point in last):
        return None
    ratios = [after.steps / before.steps for before, after in zip(last, last[1:])]
    if min(ratios) < SMALLEST_MEAN_RATIO:
        return None
    if abs(ratios[-1] / ratios[-2] - 1) > RATIO_AGREEMENT:
        return None
    return math.exp(sum(math.log(ratio) for ratio in ratios) / len(ratios))


def polynomial_fit(points: Sequence[Point]) -> Optional[Tuple[int, float]]:
    """``(degree, last slope)`` if the points (increasing ``n``) pass the polynomial
    rule; otherwise None."""
    slopes = _slopes(points)
    if len(slopes) < POLYNOMIAL_POINTS - 1:
        return None
    if abs(slopes[-1] - slopes[-2]) > SLOPE_AGREEMENT or slopes[-1] < SMALLEST_SLOPE:
        return None
    return math.floor(slopes[-1] + 0.5), slopes[-1]


def _slopes(points: Sequence[Point]) -> List[float]:
    """Slopes of log steps against log length between successive points of at least
    ``FEWEST_STEPS`` steps, so that the constant part of small runs does not decide
    them. The length, not ``n``, accounts for the prefix and suffix."""
    large = [point for point in points if point.steps >= FEWEST_STEPS]
    return [
        math.log(after.steps / before.steps) / math.log(after.length / before.length)
        for before, after in zip(large, large[1:])
    ]


def measure(
    program: Program, mode: str, candidate: Candidate, budget: StepBudget
) -> Measurement:
    """Measure ``candidate`` on ``program``, the exact program.
    The exponential series runs only for a candidate from an EDA finding."""
    runs = _Runs(program, mode, candidate, budget)
    if isinstance(candidate.finding, EdaFinding):
        points: List[Point] = []
        for n in range(1, EXPONENTIAL_PUMPS + 1):
            point = runs.at(n)
            if point is None:
                break
            points.append(point)
            ratio = exponential_fit(points)
            if ratio is not None:
                return Measurement(EXPONENTIAL, ratio, None, tuple(points), None)
        if runs.stopped and not runs.out_of_total:
            ratio = steep_exponential_fit(points)
            if ratio is not None:
                return Measurement(EXPONENTIAL, ratio, None, tuple(points), None)
        if runs.out_of_total:
            return Measurement(
                NOT_CONFIRMED, None, None, tuple(points), MEASUREMENT_BUDGET, True
            )
    growing: List[Point] = []
    n = 1
    while True:
        point = runs.at(n)
        if point is None:
            break
        growing.append(point)
        slopes = _slopes(growing)
        if len(slopes) >= 2 and max(slopes[-2:]) < SMALLEST_SLOPE - SLOPE_AGREEMENT:
            # Not a proof that growth never comes, but running a flat series up to the
            # per-run limit costs millions of steps that the other candidates need.
            break
        # ceil(sqrt(2) * n), in integers so that the series is the same everywhere.
        n = max(n + 1, math.isqrt(2 * n * n - 1) + 1)
    fit = polynomial_fit(growing)
    if fit is not None:
        return Measurement(POLYNOMIAL, None, fit[0], tuple(growing), None)
    slopes = _slopes(growing)
    # Stopped by the per-run limit while still steep, or before a slope existed at all
    # (as with --max-steps 1): the series says nothing about growth either way.
    cut_short = runs.stopped and (not slopes or slopes[-1] >= SMALLEST_SLOPE)
    reason = MEASUREMENT_BUDGET if runs.out_of_total or cut_short else NO_GROWTH
    return Measurement(
        NOT_CONFIRMED, None, None, tuple(growing), reason, runs.out_of_total
    )


class _Runs:
    """Runs of one candidate at given pump counts, each made once."""

    def __init__(
        self, program: Program, mode: str, candidate: Candidate, budget: StepBudget
    ) -> None:
        self._program = program
        self._mode = mode
        self._candidate = candidate
        self._budget = budget
        self._made: Dict[int, Point] = {}
        self.stopped = False
        self.out_of_total = False

    def at(self, n: int) -> Optional[Point]:
        """The run with ``n`` pumps, or None once a run was stopped by a budget or the
        attack string would be longer than ``MAX_ATTACK_LENGTH``."""
        made = self._made.get(n)
        if made is not None:
            return made
        candidate = self._candidate
        length = len(candidate.prefix) + n * len(candidate.pump) + len(candidate.suffix)
        if self.stopped or length > limits.MAX_ATTACK_LENGTH:
            return None
        allowance = self._budget.allowance
        text = candidate.prefix + candidate.pump * n + candidate.suffix
        try:
            steps = matcher.run(self._program, text, self._mode, allowance).steps
        except matcher.BudgetExceeded:
            self._budget.try_spend(allowance)
            self.stopped = True
            self.out_of_total = allowance < self._budget.per_run
            return None
        self._budget.try_spend(steps)
        point = Point(n, length, steps)
        self._made[n] = point
        return point
