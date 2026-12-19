"""The decision procedure: ``verdict.decide`` turns a pattern into exactly one outcome by
the steps of docs/05-architecture.md section 5.7, with the fields that outcome carries
(docs/02-product-spec.md section 3).

What this module proves:

- A pattern error is ``REJECTED`` with the parser's error, a program over
  ``MAX_PROGRAM_SIZE`` is ``REJECTED`` as too large, and an analysis limit is
  ``UNPROVEN`` with reason ``analysis budget``, in that order of precedence.
- A finitely ambiguous automaton is ``LINEAR`` when no string has more than
  ``MAX_LINEAR_PATHS`` paths, and ``UNPROVEN`` with reason ``too many paths`` otherwise
  (open question T7), with the boundary checked on both sides.
- ``(a+)+$`` is ``EXPONENTIAL`` and ``\\s+$`` in search mode ``POLYNOMIAL`` of degree 2,
  each with a candidate and measurements that the reference matcher reproduces; a
  harmless ambiguous pattern is ``UNPROVEN`` (T1); a measured degree below the
  predicted one carries a note.
- Two calls give equal verdicts.

Where expected values come from:

- Error kinds, messages and positions: CPython's ``re`` and the parser's own tests
  (tests/test_parser_rejects.py), not ``verdict``.
- Path counts: worked out by hand in the comments, and for ``abc|abd`` counted by
  brute force over the automaton built by ``build_automaton``, using the count-vector
  definition of docs/05-architecture.md section 5.4.
- Steps: ``sisyphus.matcher.run`` on the exact program, which is independent of the
  analysis. The rules applied to them are those of docs/04-theory.md section 9,
  transcribed in tests/test_measure.py (``spec_exponential``, ``spec_polynomial``).
- Predicted degrees: theory section 9, ``d + 1`` with the chain length ``d`` worked out
  by hand.
"""

from __future__ import annotations

import itertools
import re
import unittest
from typing import Dict
from unittest import mock

from sisyphus import limits
from sisyphus.ambiguity import EdaFinding, IdaFinding
from sisyphus.automaton import Automaton, build_automaton
from sisyphus.errors import AnalysisBudgetExceeded, PatternError
from sisyphus.matcher import run
from sisyphus.parser import parse
from sisyphus.program import build_program
from sisyphus.verdict import Verdict, decide
from tests.test_measure import spec_exponential, spec_polynomial


def parser_error(pattern: str) -> PatternError:
    try:
        parse(pattern)
    except PatternError as err:
        return err
    raise AssertionError("fixture: %r parses" % pattern)


def most_paths_by_brute_force(automaton: Automaton, alphabet: str, longest: int) -> int:
    """The most paths of ``automaton`` on any string over ``alphabet`` up to
    ``longest`` characters, by the count-vector definition: start with one count per
    entry of ``initial``, and on each character move every count along each
    transition whose label contains it."""
    best = 0
    for size in range(longest + 1):
        for text in itertools.product(alphabet, repeat=size):
            counts: Dict[int, int] = {}
            for state in automaton.initial:
                counts[state] = counts.get(state, 0) + 1
            for char in text:
                moved: Dict[int, int] = {}
                for state, count in counts.items():
                    for transition in automaton.transitions[state]:
                        if transition.label.contains(ord(char)):
                            target = transition.target
                            moved[target] = moved.get(target, 0) + count
                counts = moved
            best = max(best, sum(counts.values()))
    return best


class VerdictTestCase(unittest.TestCase):
    def assert_nothing_measured(self, verdict: Verdict) -> None:
        self.assertIsNone(verdict.degree)
        self.assertIsNone(verdict.predicted_degree)
        self.assertIsNone(verdict.growth_ratio)
        self.assertIsNone(verdict.candidate)
        self.assertEqual(tuple(verdict.measurements), ())
        self.assertIsNone(verdict.note)

    def assert_rejected_with(self, verdict: Verdict, expected: PatternError) -> None:
        self.assertEqual(verdict.outcome, "REJECTED")
        self.assertIsNone(verdict.reason)
        self.assert_nothing_measured(verdict)
        # SPEC: section 5.7 says "REJECTED (error)" without the error's form; read
        # here as the PatternError itself, so its fields are compared.
        error = verdict.error
        self.assertEqual(
            (error.kind, error.message, error.position, error.feature, error.limit),
            (expected.kind, expected.message, expected.position, expected.feature, expected.limit),
        )

    def assert_linear(self, verdict: Verdict) -> None:
        self.assertEqual(verdict.outcome, "LINEAR")
        self.assertIsNone(verdict.reason)
        self.assertIsNone(verdict.error)
        self.assert_nothing_measured(verdict)

    def assert_unproven_before_measuring(self, verdict: Verdict, reason: str) -> None:
        self.assertEqual(verdict.outcome, "UNPROVEN")
        self.assertEqual(verdict.reason, reason)
        self.assertIsNone(verdict.error)
        self.assert_nothing_measured(verdict)

    def assert_measurements_reproduce(self, verdict: Verdict) -> None:
        """Every point is a real run: same length and same steps on the exact program."""
        program = build_program(parse(verdict.pattern, verdict.flags))
        candidate = verdict.candidate
        self.assertTrue(verdict.measurements)
        for point in verdict.measurements:
            text = candidate.prefix + candidate.pump * point.n + candidate.suffix
            self.assertEqual(point.length, len(text))
            self.assertEqual(run(program, text, verdict.mode).steps, point.steps)


class RejectedTests(VerdictTestCase):
    def test_syntax_error(self) -> None:
        verdict = decide("(")
        # re.compile("(") raises "missing ), unterminated subpattern at position 0".
        with self.assertRaises(re.error) as caught:
            re.compile("(")
        self.assertEqual(verdict.error.message, caught.exception.msg)
        self.assertEqual(verdict.error.position, caught.exception.pos)
        self.assert_rejected_with(verdict, parser_error("("))
        self.assertEqual(verdict.error.kind, "syntax")

    def test_backreference_is_unsupported(self) -> None:
        verdict = decide("(a)\\1")
        self.assert_rejected_with(verdict, parser_error("(a)\\1"))
        # tests/test_parser_rejects.py: feature "backreference" at position 3.
        self.assertEqual(
            (verdict.error.kind, verdict.error.feature, verdict.error.position),
            ("unsupported", "backreference", 3),
        )

    def test_program_over_the_size_limit_is_too_large(self) -> None:
        # Ten literal characters compile to at least ten CHAR instructions and a MATCH,
        # over a limit of 5.
        with mock.patch.object(limits, "MAX_PROGRAM_SIZE", 5):
            verdict = decide("abcdefghij")
        self.assertEqual(verdict.outcome, "REJECTED")
        self.assertEqual(verdict.error.kind, "too_large")
        self.assertEqual(verdict.error.limit, "program size")
        self.assert_nothing_measured(verdict)

    def test_pattern_error_comes_before_size(self) -> None:
        with mock.patch.object(limits, "MAX_PROGRAM_SIZE", 5):
            verdict = decide("abcdefghij(")
        self.assert_rejected_with(verdict, parser_error("abcdefghij("))
        self.assertEqual(verdict.error.kind, "syntax")

    def test_size_comes_before_an_analysis_limit(self) -> None:
        with mock.patch.multiple(limits, MAX_PROGRAM_SIZE=5, MAX_AUTOMATON_STATES=1):
            verdict = decide("abcdefghij")
        self.assertEqual(verdict.outcome, "REJECTED")
        self.assertEqual(verdict.error.kind, "too_large")


class AnalysisLimitTests(VerdictTestCase):
    def test_automaton_state_limit_is_an_analysis_budget(self) -> None:
        # "abc" in match mode has three character states, more than one. Match mode,
        # because in search mode build_automaton adds RETRY without the limit check,
        # and with a limit of 1 the check (len(states) == limit) is then never met.
        with mock.patch.object(limits, "MAX_AUTOMATON_STATES", 1):
            with self.assertRaises(AnalysisBudgetExceeded):
                build_automaton(build_program(parse("abc"), analysis=True), "match")
            verdict = decide("abc", mode="match")
        self.assert_unproven_before_measuring(verdict, "analysis budget")


class LinearTests(VerdictTestCase):
    def test_small_finite_pattern_is_linear(self) -> None:
        verdict = decide("abc|abd", mode="fullmatch")
        self.assert_linear(verdict)
        self.assertEqual(
            (verdict.pattern, verdict.mode, verdict.flags), ("abc|abd", "fullmatch", "")
        )

    def test_path_limit_boundary(self) -> None:
        # T has states a1 b1 c1 and a2 b2 d2; "a" and "ab" have two paths each, every
        # other string at most one. Brute force over every string of up to four
        # characters from a, b, c, d and one outsider agrees.
        automaton = build_automaton(build_program(parse("abc|abd"), analysis=True), "fullmatch")
        self.assertEqual(most_paths_by_brute_force(automaton, "abcdz", 4), 2)
        with mock.patch.object(limits, "MAX_LINEAR_PATHS", 2):
            self.assert_linear(decide("abc|abd", mode="fullmatch"))
        with mock.patch.object(limits, "MAX_LINEAR_PATHS", 1):
            verdict = decide("abc|abd", mode="fullmatch")
        self.assert_unproven_before_measuring(verdict, "too many paths")

    def test_t7_pattern_has_too_many_paths(self) -> None:
        # (?:a?){30}a{30} in match mode: on "aa" the two letters are read by two of
        # the thirty a? copies (C(30, 2) = 435), by one copy and the first a of a{30}
        # (30), or by the first two a of a{30} (1): 466 paths, over 100.
        verdict = decide("(?:a?){30}a{30}", mode="match")
        self.assert_unproven_before_measuring(verdict, "too many paths")

    def test_trailing_whitespace_in_fullmatch_is_linear(self) -> None:
        # Without search's retry, \s+ followed by the end has one path per string.
        self.assert_linear(decide("\\s+$", mode="fullmatch"))


class MeasuredTests(VerdictTestCase):
    def test_nested_plus_with_end_anchor_is_exponential(self) -> None:
        verdict = decide("(a+)+$")
        self.assertEqual(verdict.outcome, "EXPONENTIAL")
        self.assertIsNone(verdict.reason)
        self.assertIsNone(verdict.error)
        self.assertIsNone(verdict.degree)
        # T is exponential, not polynomial, so nothing is predicted.
        self.assertIsNone(verdict.predicted_degree)
        self.assertIsInstance(verdict.candidate.finding, EdaFinding)
        self.assert_measurements_reproduce(verdict)
        steps = [point.steps for point in verdict.measurements]
        self.assertIsNotNone(spec_exponential(steps))
        self.assertAlmostEqual(verdict.growth_ratio, spec_exponential(steps), places=9)
        self.assertGreaterEqual(verdict.growth_ratio, 1.9)
        if verdict.candidate.total_failure:
            for point in verdict.measurements:
                candidate = verdict.candidate
                text = candidate.prefix + candidate.pump * point.n + candidate.suffix
                self.assertIsNone(re.search("(a+)+$", text))

    def test_exponential_reproduces_at_another_length(self) -> None:
        # docs/06-test-plan.md section 4.6: re-measured at a pump count the tool did not
        # use, one past its last, the steps still grow by at least 1.5 per pump. This
        # check is not bound by the tool's per-run limit, so its budget is far above.
        verdict = decide("(a+)+$")
        candidate = verdict.candidate
        program = build_program(parse("(a+)+$"))
        last = verdict.measurements[-1]
        text = candidate.prefix + candidate.pump * (last.n + 1) + candidate.suffix
        steps = run(program, text, "search", 1000 * limits.MAX_STEPS_PER_RUN).steps
        self.assertGreaterEqual(steps / last.steps, 1.5)

    def test_tiny_total_is_a_measurement_budget(self) -> None:
        # Both fits need a count of at least 1000 steps, which a total of 100 cannot
        # pay for; the run it stops was allowed fewer than MAX_STEPS_PER_RUN steps.
        with mock.patch.object(limits, "MAX_TOTAL_STEPS", 100):
            verdict = decide("(a+)+$")
        self.assertEqual(verdict.outcome, "UNPROVEN")
        self.assertEqual(verdict.reason, "measurement budget")
        # An UNPROVEN verdict after measuring carries the first candidate.
        self.assertIsNotNone(verdict.candidate)

    def test_trailing_whitespace_in_search_is_quadratic(self) -> None:
        # Search's retry state and the \s+ loop form one IDA pair: d = 1, predicted
        # degree 2 (theory section 9).
        verdict = decide("\\s+$")
        self.assertEqual(verdict.outcome, "POLYNOMIAL")
        self.assertEqual(verdict.degree, 2)
        self.assertEqual(verdict.predicted_degree, 2)
        self.assertIsNone(verdict.note)
        self.assertIsNone(verdict.growth_ratio)
        self.assertIsInstance(verdict.candidate.finding, IdaFinding)
        self.assert_measurements_reproduce(verdict)
        series = [(p.n, p.length, p.steps) for p in verdict.measurements]
        self.assertEqual(spec_polynomial(series)[0], 2)

    def test_measured_degree_below_prediction_carries_a_note(self) -> None:
        # a*a*a*a*$ in search mode: the retry state and the four loops chain four IDA
        # pairs, predicted degree 5. Within the step budget the slope reaches about
        # 4.24 (docs/10-experiments.md section 9), so the measured degree is 4.
        verdict = decide("a*a*a*a*$")
        self.assertEqual(verdict.outcome, "POLYNOMIAL")
        self.assertEqual(verdict.predicted_degree, 5)
        self.assertEqual(verdict.degree, 4)
        self.assertIsNotNone(verdict.note)

    def test_ambiguous_but_harmless_is_unproven(self) -> None:
        # Open question T1, decided (a): (a+)+ has EDA, so it is never LINEAR. No
        # suffix makes it fail (every run of a matches), so its counts are linear and
        # no candidate grows. Its one EDA finding has no total-failure suffix and no
        # restricted one (the pumped states accept before any character), so it gives
        # one candidate per one-character suffix (two atoms: [a] and the rest) and one
        # with the empty suffix: three (architecture section 5.4). Each polynomial
        # series is flat (slopes near 1) and stops early (section 5.5), so all three
        # are measured inside the total and the reason is "no witness".
        verdict = decide("(a+)+")
        self.assertEqual(verdict.outcome, "UNPROVEN")
        self.assertEqual(verdict.reason, "no witness")
        self.assertIsNotNone(verdict.candidate)
        self.assert_measurements_reproduce(verdict)

    def test_same_input_same_verdict(self) -> None:
        for pattern in ("(a+)+$", "abc|abd", "(?:a?){30}a{30}"):
            with self.subTest(pattern=pattern):
                self.assertEqual(decide(pattern), decide(pattern))


if __name__ == "__main__":
    unittest.main()
