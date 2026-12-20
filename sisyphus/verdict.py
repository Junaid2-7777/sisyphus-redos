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
from sisyphus.ambiguity import EXPONENTIAL as EXPONENTIAL_T, FINITE, POLYNOMIAL as POLYNOMIAL_T, analyse
from sisyphus.automaton import build_automaton
from sisyphus.errors import AnalysisBudgetExceeded, PatternError
from sisyphus.measure import (
    EXPONENTIAL as EXPONENTIAL_FIT,
    MEASUREMENT_BUDGET,
    NOT_CONFIRMED,
    POLYNOMIAL as POLYNOMIAL_FIT,
    Measurement,
    Point,
    StepBudget,
    measure,
)
from sisyphus.parser import parse
from sisyphus.paths import most_paths
from sisyphus.program import build_program, widened_bound
from sisyphus.witness import Candidate, blocked_candidates, candidates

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


def decide(pattern: str, flags: str = "", mode: str = "search",
           max_steps: Optional[int] = None) -> Verdict:
    """The verdict for ``pattern`` under ``flags`` in ``mode``. Both are assumed
    valid: the command line checks them. ``max_steps`` bounds each measurement run."""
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
        widened = widened_bound(parsed.tree)
    except AnalysisBudgetExceeded:
        return unproven(ANALYSIS_BUDGET)
    if not found:
        return unproven(NO_WITNESS)

    predicted = ambiguity.degree + 1 if ambiguity.kind == POLYNOMIAL_T else None
    budget = StepBudget(max_steps)
    measured, short, out_of_total = _measure_all(exact, mode, found, budget, widened)
    fits = (EXPONENTIAL_FIT, POLYNOMIAL_FIT)
    if (mode == "search" and not short and not out_of_total
            and not any(measurement.kind in fits for _, measurement in measured)):
        try:
            blocked = blocked_candidates(automaton, ambiguity, alphabet)
        except AnalysisBudgetExceeded:
            blocked = ()
        extra, short, out_of_total = _measure_all(exact, mode, blocked, budget, widened)
        if any(measurement.kind in fits for _, measurement in extra):
            measured = extra
    if (ambiguity.kind == EXPONENTIAL_T and not short and not out_of_total
            and not any(measurement.kind in fits for _, measurement in measured)):
        hidden_degree, masked = masked_candidates(automaton, alphabet)
        extra, short, _ = _measure_all(exact, mode, masked, budget, widened)
        if any(measurement.kind in fits for _, measurement in extra):
            measured = extra
            predicted = hidden_degree + 1
    return _verdict(pattern, mode, flags, predicted, measured, short, unproven)


def masked_candidates(automaton, alphabet) -> Tuple[Optional[int], Tuple[Candidate, ...]]:
    """An EDA whose pump does not grow can hide a real IDA elsewhere (T15): the IDA
    degree and its candidates, or (None, ()) if there is none or a limit is hit."""
    try:
        hidden = analyse(automaton, ida_only=True)
        if hidden.kind != POLYNOMIAL_T:
            return None, ()
        return hidden.degree, candidates(automaton, hidden, alphabet)
    except AnalysisBudgetExceeded:
        return None, ()


def _measure_all(exact, mode: str, found, budget: StepBudget, widened: Optional[int]):
    """Measure candidates in order until the total budget runs out."""
    measured = []
    short = False
    out_of_total = False
    for candidate in found:
        measurement = measure(exact, mode, candidate, budget)
        if (
            measurement.kind == POLYNOMIAL_FIT
            and widened is not None
            and measurement.points[-1].length <= widened
        ):
            # The series never reached the length where the widened loop's bound
            # starts to matter, so the growth it saw may not last.
            measurement = measurement._replace(
                kind=NOT_CONFIRMED, degree=None, reason=MEASUREMENT_BUDGET
            )
        if measurement.reason == MEASUREMENT_BUDGET:
            short = True
        measured.append((candidate, measurement))
        if measurement.out_of_total:
            out_of_total = True
            break
    return measured, short, out_of_total


def _verdict(pattern: str, mode: str, flags: str, predicted: Optional[int], measured,
             short: bool, unproven) -> Verdict:

    best = _best(measured, EXPONENTIAL_FIT, lambda measurement: measurement.ratio)
    if best is not None:
        candidate, measurement = best
        return Verdict(
            pattern, mode, flags, EXPONENTIAL,
            growth_ratio=measurement.ratio,
            candidate=candidate,
            measurements=measurement.points,
        )
    def degree(measurement: Measurement) -> int:
        # Theory bounds the degree by d + 1 (docs/04-theory.md section 9); a larger
        # measured slope is a series that has not settled yet.
        if predicted is None:
            return measurement.degree
        return min(measurement.degree, predicted)

    best = _best(measured, POLYNOMIAL_FIT, degree)
    if best is not None:
        candidate, measurement = best
        note = None
        if predicted is not None and measurement.degree != predicted:
            note = "measured degree %d, theory predicts %d" % (measurement.degree, predicted)
        return Verdict(
            pattern, mode, flags, POLYNOMIAL,
            degree=degree(measurement),
            predicted_degree=predicted,
            candidate=candidate,
            measurements=measurement.points,
            note=note,
        )
    # A budget stop means a candidate was not measured to the end.
    first_candidate, first_measurement = measured[0]
    return unproven(
        MEASUREMENT_BUDGET if short else NO_WITNESS,
        predicted_degree=predicted,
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
