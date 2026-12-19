"""Pattern -> one verdict: LINEAR, POLYNOMIAL, EXPONENTIAL, UNPROVEN or REJECTED.

Invariant: three answers about cost, never two. ``LINEAR`` only when T has no IDA and
its most paths on one string are at most ``MAX_LINEAR_PATHS`` (docs/04-theory.md
section 6, open question T7). ``EXPONENTIAL`` and ``POLYNOMIAL`` only when the reference
matcher's step counts on a concrete attack string were measured to grow that way
(``measure``). Everything else, including every analysis or measurement limit, is
``UNPROVEN`` with its reason, never folded into ``LINEAR``.

The procedure is docs/05-architecture.md section 5.7. Its stop conditions are checked in
a fixed order, so the same pattern always ends the same way.
"""

from __future__ import annotations

from typing import NamedTuple, Optional, Tuple

from sisyphus import limits
from sisyphus.alphabet import atoms
from sisyphus.ambiguity import FINITE, POLYNOMIAL as POLYNOMIAL_T, analyse
from sisyphus.automaton import build_automaton
from sisyphus.errors import AnalysisBudgetExceeded, PatternError
from sisyphus.measure import (
    EXPONENTIAL as EXPONENTIAL_FIT,
    MEASUREMENT_BUDGET,
    POLYNOMIAL as POLYNOMIAL_FIT,
    Measurement,
    Point,
    StepBudget,
    measure,
)
from sisyphus.parser import parse
from sisyphus.paths import most_paths
from sisyphus.program import build_program
from sisyphus.witness import Candidate, candidates

LINEAR = "LINEAR"
POLYNOMIAL = "POLYNOMIAL"
EXPONENTIAL = "EXPONENTIAL"
UNPROVEN = "UNPROVEN"
REJECTED = "REJECTED"

ANALYSIS_BUDGET = "analysis budget"
TOO_MANY_PATHS = "too many paths"
NO_WITNESS = "no witness"


class Verdict(NamedTuple):
    pattern: str
    mode: str
    flags: str
    outcome: str
    reason: Optional[str] = None
    degree: Optional[int] = None
    predicted_degree: Optional[int] = None
    growth_ratio: Optional[float] = None
    candidate: Optional[Candidate] = None
    measurements: Tuple[Point, ...] = ()
    note: Optional[str] = None
    error: Optional[PatternError] = None


def decide(pattern: str, flags: str = "", mode: str = "search") -> Verdict:
    """The verdict for ``pattern`` under ``flags`` in ``mode``. Both are assumed
    valid: the command line checks them."""
    try:
        parsed = parse(pattern, flags)
        exact = build_program(parsed)
    except PatternError as error:
        return Verdict(pattern, mode, flags, REJECTED, error=error)

    def unproven(reason: str, **found) -> Verdict:
        return Verdict(pattern, mode, flags, UNPROVEN, reason=reason, **found)

    try:
        automaton = build_automaton(build_program(parsed, analysis=True), mode)
        ambiguity = analyse(automaton)
        alphabet = atoms(automaton)
        if ambiguity.kind == FINITE:
            if most_paths(automaton, alphabet, limits.MAX_LINEAR_PATHS) is None:
                return unproven(TOO_MANY_PATHS)
            return Verdict(pattern, mode, flags, LINEAR)
        found = candidates(automaton, ambiguity, alphabet)
    except AnalysisBudgetExceeded:
        return unproven(ANALYSIS_BUDGET)
    if not found:
        return unproven(NO_WITNESS)

    budget = StepBudget()
    measured = []
    ran_out = False
    for candidate in found:
        measurement = measure(exact, mode, candidate, budget)
        measured.append((candidate, measurement))
        if measurement.reason == MEASUREMENT_BUDGET:
            ran_out = True
            break
    predicted = ambiguity.degree + 1 if ambiguity.kind == POLYNOMIAL_T else None

    best = _best(measured, EXPONENTIAL_FIT, lambda measurement: measurement.ratio)
    if best is not None:
        candidate, measurement = best
        return Verdict(
            pattern, mode, flags, EXPONENTIAL,
            growth_ratio=measurement.ratio,
            candidate=candidate,
            measurements=measurement.points,
        )
    best = _best(measured, POLYNOMIAL_FIT, lambda measurement: measurement.degree)
    if best is not None:
        candidate, measurement = best
        note = None
        if predicted is not None and measurement.degree != predicted:
            note = "measured degree %d, theory predicts %d" % (measurement.degree, predicted)
        return Verdict(
            pattern, mode, flags, POLYNOMIAL,
            degree=measurement.degree,
            predicted_degree=predicted,
            candidate=candidate,
            measurements=measurement.points,
            note=note,
        )
    # A measurement that ran out was not finished, so some candidate went unmeasured.
    first_candidate, first_measurement = measured[0]
    return unproven(
        MEASUREMENT_BUDGET if ran_out else NO_WITNESS,
        candidate=first_candidate,
        measurements=first_measurement.points,
    )


def _best(measured, kind, size) -> Optional[Tuple[Candidate, Measurement]]:
    """The measurement of ``kind`` with the largest ``size``, the first on a tie."""
    best = None
    for candidate, measurement in measured:
        if measurement.kind == kind and (best is None or size(measurement) > size(best[1])):
            best = (candidate, measurement)
    return best
