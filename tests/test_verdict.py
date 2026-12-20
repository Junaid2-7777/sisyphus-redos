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
from sisyphus.ambiguity import analyse
from sisyphus.measure import Measurement, Point
from sisyphus.verdict import Verdict, decide
from sisyphus.witness import Candidate
from tests.test_measure import spec_exponential, spec_polynomial, spec_steep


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
        # CPython factors the a out and keeps a branch: a(?:.c|bd) (re._parser dump:
        # LITERAL a, BRANCH [ANY, LITERAL c] or [LITERAL b, LITERAL d]). abc|abd would
        # become ab[cd], one path. T has states a, ., c, b, d; "a" and "ab" have two
        # paths each (through . and through b), every other string at most one. Brute
        # force over every string of up to four characters from a, b, c, d and one
        # outsider agrees.
        pattern = "a.c|abd"
        automaton = build_automaton(build_program(parse(pattern), analysis=True), "fullmatch")
        self.assertEqual(most_paths_by_brute_force(automaton, "abcdz", 4), 2)
        with mock.patch.object(limits, "MAX_LINEAR_PATHS", 2):
            self.assert_linear(decide(pattern, mode="fullmatch"))
        with mock.patch.object(limits, "MAX_LINEAR_PATHS", 1):
            verdict = decide(pattern, mode="fullmatch")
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



def fake_candidates(count: int):
    """Stand-ins for the witness search: distinct strings, no finding needed."""
    return tuple(Candidate("", "p%d" % index, "", None, True) for index in range(count))


def fake(kind, ratio=None, degree=None, reason=None, out_of_total=False, tag=0):
    """A measurement whose one point is tagged, so a test can tell whose it is."""
    return Measurement(
        kind=kind,
        ratio=ratio,
        degree=degree,
        points=(Point(tag, tag, tag),),
        reason=reason,
        out_of_total=out_of_total,
    )


class SelectionTests(VerdictTestCase):
    """docs/05-architecture.md section 5.7, with the witness search and the measurement
    replaced by scripted results. (a+)+$ only gets the analysis to the candidates."""

    def decide_with(self, measurements):
        found = fake_candidates(len(measurements))
        measure = mock.Mock(side_effect=list(measurements))
        # The T15 fallbacks are stubbed out: these tests choose among the given candidates.
        with mock.patch("sisyphus.verdict.candidates", return_value=found), mock.patch(
            "sisyphus.verdict.measure", measure
        ), mock.patch("sisyphus.verdict.blocked_candidates", return_value=()), mock.patch(
            "sisyphus.verdict.masked_candidates", return_value=(None, ())
        ):
            verdict = decide("(a+)+$")
        return verdict, found, measure

    def test_highest_ratio_wins_first_on_a_tie(self) -> None:
        verdict, found, _ = self.decide_with(
            [fake("exponential", ratio=3.0, tag=0), fake("exponential", ratio=4.0, tag=1),
             fake("exponential", ratio=4.0, tag=2)]
        )
        self.assertEqual(verdict.outcome, "EXPONENTIAL")
        self.assertIs(verdict.candidate, found[1])
        self.assertEqual(verdict.growth_ratio, 4.0)
        self.assertEqual(verdict.measurements, (Point(1, 1, 1),))

    def test_exponential_beats_any_polynomial(self) -> None:
        verdict, found, _ = self.decide_with(
            [fake("polynomial", degree=6, tag=0), fake("exponential", ratio=2.0, tag=1)]
        )
        self.assertEqual(verdict.outcome, "EXPONENTIAL")
        self.assertIs(verdict.candidate, found[1])

    def test_highest_degree_wins_first_on_a_tie(self) -> None:
        verdict, found, _ = self.decide_with(
            [fake("polynomial", degree=2, tag=0), fake("polynomial", degree=3, tag=1),
             fake("polynomial", degree=3, tag=2)]
        )
        self.assertEqual(verdict.outcome, "POLYNOMIAL")
        self.assertIs(verdict.candidate, found[1])
        self.assertEqual(verdict.degree, 3)

    def test_unproven_carries_the_first_candidate_and_its_points(self) -> None:
        verdict, found, _ = self.decide_with(
            [fake("not confirmed", reason="no growth", tag=0),
             fake("not confirmed", reason="no growth", tag=1)]
        )
        self.assertEqual((verdict.outcome, verdict.reason), ("UNPROVEN", "no witness"))
        self.assertIs(verdict.candidate, found[0])
        self.assertEqual(verdict.measurements, (Point(0, 0, 0),))

    def test_regression_measuring_goes_on_after_a_run_limit_stop(self) -> None:
        # Found by the M4 review: a candidate stopped by the per-run limit, with the
        # total not spent, ended all measuring. Section 5.7 measures "until all are
        # measured or the total runs out".
        verdict, found, measure = self.decide_with(
            [fake("not confirmed", reason="measurement budget", tag=0),
             fake("exponential", ratio=2.5, tag=1)]
        )
        self.assertEqual(measure.call_count, 2)
        self.assertEqual(verdict.outcome, "EXPONENTIAL")
        self.assertIs(verdict.candidate, found[1])

    def test_measuring_stops_when_the_total_runs_out(self) -> None:
        verdict, found, measure = self.decide_with(
            [fake("not confirmed", reason="measurement budget", out_of_total=True, tag=0),
             fake("exponential", ratio=2.5, tag=1)]
        )
        self.assertEqual(measure.call_count, 1)
        self.assertEqual((verdict.outcome, verdict.reason), ("UNPROVEN", "measurement budget"))
        self.assertIs(verdict.candidate, found[0])

    def test_a_run_limit_stop_alone_is_a_measurement_budget(self) -> None:
        # The steps were still growing faster than linearly when a run hit its limit
        # (section 5.5), so the budget, not the absence of growth, ended it.
        verdict, _, measure = self.decide_with(
            [fake("not confirmed", reason="no growth", tag=0),
             fake("not confirmed", reason="measurement budget", tag=1)]
        )
        self.assertEqual(measure.call_count, 2)
        self.assertEqual((verdict.outcome, verdict.reason), ("UNPROVEN", "measurement budget"))


class ReviewRegressionTests(VerdictTestCase):
    """Patterns the M4 adversarial review found wrong. CPython timings are the
    reviewer's, recorded in docs/10-experiments.md section 10."""

    def test_regression_later_branch_exponential_is_found(self) -> None:
        # The first candidates come from the polynomial left branch and are stopped
        # by the per-run limit; the (bb|bb)* branch is exponential. CPython,
        # re.search on 'bbbb' * n + 'a': 0.001, 0.004, 0.014 s for n = 6, 7, 8.
        verdict = decide("(a|a)*a*a*a*a*a*$|(bb|bb)*$")
        self.assertEqual(verdict.outcome, "EXPONENTIAL")

    def test_regression_degree_four_is_not_exponential(self) -> None:
        # The (?:b|b)* loop is never reached after a $ that needs the newline last,
        # so the growth is the [ab]* chain's, about degree 4: CPython re.search on
        # '\n' + 'bb' * n takes 0.016, 0.229, 3.46 s for n = 40, 80, 160.
        verdict = decide("[ab]*[ab]*[ab]*$\n(?:b|b)*c")
        self.assertNotEqual(verdict.outcome, "EXPONENTIAL")

    def test_regression_degree_is_capped_by_the_prediction(self) -> None:
        # Found by the review on (?:a|b){76,}a*c, whose slopes 2.82 and 2.52 rounded
        # to 3 while CPython's times quadruple per doubling (0.013, 0.052, 0.230 s for
        # L = 5000, 10000, 20000). With CPython's rewrite that pattern is
        # [ab]{76,}a*c and no longer reaches a fit, so the cap is pinned with a
        # scripted measurement on \s+$, whose T predicts d + 1 = 2.
        found = fake_candidates(1)
        with mock.patch("sisyphus.verdict.candidates", return_value=found), mock.patch(
            "sisyphus.verdict.measure", return_value=fake("polynomial", degree=3)
        ):
            verdict = decide("\\s+$")
        self.assertEqual(verdict.outcome, "POLYNOMIAL")
        self.assertEqual(verdict.degree, 2)
        self.assertEqual(verdict.predicted_degree, 2)
        self.assertIn("measured degree 3", verdict.note)
        # And the pattern as written is never given degree 3 now.
        self.assertNotEqual(decide("(?:a|b){76,}a*c", "", "match").degree, 3)

    def test_regression_widened_bound_not_measured_past_is_unproven(self) -> None:
        # a{0,1000} is widened to a* for the analysis; the exact program has at most
        # about 1001 paths, so it is linear past length 1000, but the budget stops the
        # series near length 421. CPython re.match on 'a' * L: 0.002, 0.004, 0.008,
        # 0.016 s for L = 2000, 4000, 8000, 16000.
        verdict = decide("a+a{0,1000}b", "", "match")
        self.assertEqual((verdict.outcome, verdict.reason), ("UNPROVEN", "measurement budget"))

    def test_steep_exponentials_are_confirmed_on_few_points(self) -> None:
        # Open question T14, decided (b). The pump reads both cycles, so these grow
        # about 9x per pump and the per-run limit stops the series after four points.
        # CPython re.search on 'a' * n + 'b' for (a|a|a)+$: 0.0008, 0.0055, 0.0401 s at
        # n = 8, 10, 12; on '0' * n + ' ' for (\d+|\w+)+$: 0.001, 0.0073, 0.068 s
        # (docs/10-experiments.md section 10).
        for pattern in ("(a|a|a)+$", "(\\d+|\\w+)+$"):
            with self.subTest(pattern=pattern):
                verdict = decide(pattern)
                self.assertEqual(verdict.outcome, "EXPONENTIAL")
                steps = [point.steps for point in verdict.measurements]
                self.assertLess(len(steps), 6)
                self.assertAlmostEqual(verdict.growth_ratio, spec_steep(steps), places=9)

    def test_steep_series_that_has_not_settled_stays_unproven(self) -> None:
        # (a|a|a|a)+$ gets three points before the per-run stop; its ratios, about
        # 17.1 and 16.1, are 6% apart, outside the 5% the rule allows. Measured on the
        # reference matcher: 224, 3838, 61852 steps at n = 1, 2, 3.
        verdict = decide("(a|a|a|a)+$")
        self.assertEqual((verdict.outcome, verdict.reason), ("UNPROVEN", "measurement budget"))

    def test_unproven_after_measuring_carries_the_predicted_degree(self) -> None:
        # Section 5.7: predicted_degree is d + 1 whenever T is polynomial.
        verdict = decide("(.*a){8}$")
        automaton = build_automaton(build_program(parse("(.*a){8}$"), analysis=True), "search")
        self.assertEqual(verdict.outcome, "UNPROVEN")
        self.assertEqual(verdict.predicted_degree, analyse(automaton).degree + 1)


if __name__ == "__main__":
    unittest.main()


class FirstBranchMatchRegressionTests(unittest.TestCase):
    """Open question T15. In search mode, an earlier branch can match at position 0
    and end the search at once, as ``^a+`` does on ``'a' * n + 'b'`` in ``^a+|a+$``.
    A character before the pump that the earlier branch cannot start with blocks it.
    CPython re.search(r'^a+|a+$', 'b' + 'a' * n + 'b'): 0.16, 0.54, 1.51 s at
    n = 5000, 10000, 20000, about 3x per doubling. The Stack Overflow post-mortem
    pattern grows the same way on 'b' + ' ' * n + 'b': 0.10, 0.45, 2.26 s."""

    def test_anchored_first_branch_does_not_hide_a_quadratic_second(self) -> None:
        for pattern in ("^a+|a+$", "^\\s+|\\s+$", "^[\\s\\u200c]+|[\\s\\u200c]+$"):
            with self.subTest(pattern=pattern):
                verdict = decide(pattern)
                self.assertEqual((verdict.outcome, verdict.degree), ("POLYNOMIAL", 2))
                self.assertNotEqual(verdict.candidate.prefix, "")


class MaskedIdaRegressionTests(unittest.TestCase):
    """Open question T15, urllib3 (CVE-2021-33503, corpus/incidents.json). The analysis
    finds an EDA in the IPv6 zone-ID part whose pump does not grow, and with an EDA
    present it collected no IDA findings, so the '(.*)@' ambiguity the advisory
    describes ("catastrophic backtracking" on many '@') was never tried. The advisory
    is the source of the expected value: the pattern is vulnerable. CPython re.match
    on 'a@' * n + '#' with re.S | re.U: 0.071, 0.269, 1.103 s at n = 1000, 2000, 4000,
    about 4x per doubling."""

    def test_urllib3_authority_regex_is_found_vulnerable(self) -> None:
        import json
        import os

        path = os.path.join(os.path.dirname(__file__), os.pardir, "corpus", "incidents.json")
        with open(path, encoding="utf-8") as stream:
            entry = [e for e in json.load(stream) if e["what"].startswith("urllib3")][0]
        verdict = decide(entry["pattern"], entry["flags"], entry["mode"])
        self.assertIn(verdict.outcome, ("POLYNOMIAL", "EXPONENTIAL"))
        self.assertIn("@", verdict.candidate.pump)
