"""Fuzz properties F6 to F10 of docs/06-test-plan.md section 7, on the decision
procedure. F1 to F5 live with the parser, matcher and automaton tests.

Patterns come from the seeded generator in tests/support.py. ``SISYPHUS_FUZZ`` sets
the count for a deep run; the default keeps the suite short, because each verdict may
measure. No expected value comes from the code under test: F6 uses the reference
matcher's step counts, F7 re-measures on the reference matcher at a longer length, and
F8 to F10 are properties of every run.
"""

from __future__ import annotations

import random
import unittest

from sisyphus import matcher
from sisyphus.errors import PatternError
from sisyphus.parser import parse
from sisyphus.program import build_program
from sisyphus.report import render_json
from sisyphus.verdict import EXPONENTIAL, LINEAR, POLYNOMIAL, REJECTED, UNPROVEN, decide
from tests.support import fuzz_count, generate_patterns, print_generated

SEED = 20261220
MODES = ("search", "match", "fullmatch")
OUTCOMES = (LINEAR, POLYNOMIAL, EXPONENTIAL, UNPROVEN, REJECTED)


def verdicts():
    rng = random.Random(SEED)
    for generated in generate_patterns(SEED, fuzz_count(30)):
        pattern, flags = print_generated(generated)
        yield pattern, flags, rng.choice(MODES)


class VerdictFuzzTests(unittest.TestCase):
    def test_f6_to_f10(self) -> None:
        checked = 0
        for pattern, flags, mode in verdicts():
            with self.subTest(pattern=pattern, flags=flags, mode=mode):
                # F8, F9: a defined outcome, never an exception.
                verdict = decide(pattern, flags, mode)
                self.assertIn(verdict.outcome, OUTCOMES)
                # F10: identical output on a second run.
                self.assertEqual(render_json(verdict), render_json(decide(pattern, flags, mode)))
                if verdict.outcome == LINEAR:
                    self.check_linear_bound(pattern, flags, mode)
                elif verdict.outcome in (EXPONENTIAL, POLYNOMIAL):
                    self.check_growth_continues(pattern, flags, mode, verdict)
                checked += 1
        self.assertGreater(checked, 0)

    def check_linear_bound(self, pattern: str, flags: str, mode: str) -> None:
        """F6: docs/06 section 4.8 with a few pumps from the generator's alphabet."""
        try:
            program = build_program(parse(pattern, flags))
        except PatternError:
            return
        for pump in ("a", "b", "ab", "x", " "):
            for suffix in ("", "!"):
                short = matcher.run(program, pump * 50 + suffix, mode).steps
                long = matcher.run(program, pump * 200 + suffix, mode).steps
                self.assertLessEqual(long, 4.6 * short + 100, (pump, suffix))

    def check_growth_continues(self, pattern: str, flags: str, mode: str, verdict) -> None:
        """F7: one step past the last measured point, the attack still costs more."""
        program = build_program(parse(pattern, flags))
        candidate, last = verdict.candidate, verdict.measurements[-1]
        further = last.n + 1 if verdict.outcome == EXPONENTIAL else 2 * last.n
        text = candidate.prefix + candidate.pump * further + candidate.suffix
        try:
            steps = matcher.run(program, text, mode).steps
        except matcher.BudgetExceeded:
            return  # past the per-run limit: more than any measured point
        self.assertGreater(steps, last.steps)


if __name__ == "__main__":
    unittest.main()
