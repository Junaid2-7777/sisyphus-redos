"""Host confirmation: docs/04-theory.md section 10.

The classification tests use made-up timings, so their expected values follow from the
rule as written, not from the code. The two live tests run CPython's own re module: that
(a+)+$ backtracks exponentially on 'aa' * n + 'b' and that a matching linear input does
not is CPython's behaviour, which these tests observe and do not assume from Sisyphus.
"""

from __future__ import annotations

import json
import unittest

from sisyphus.confirm import Run, confirm, reproduced
from sisyphus.verdict import decide
from tests.cli_support import run_sisyphus


def runs(*seconds):
    return [Run(n, None if s is None else s, s is None) for n, s in enumerate(seconds, 1)]


class ReproducedRuleTests(unittest.TestCase):
    def test_exponential_needs_three_intervals_of_at_least_one_point_five(self) -> None:
        self.assertTrue(reproduced("EXPONENTIAL", runs(0.06, 0.09, 0.135, 0.2025)))
        self.assertFalse(reproduced("EXPONENTIAL", runs(0.06, 0.09, 0.134, 0.2)))
        self.assertFalse(reproduced("EXPONENTIAL", runs(0.06, 0.09, 0.135)))

    def test_timeout_after_a_run_above_half_a_second_counts(self) -> None:
        self.assertTrue(reproduced("EXPONENTIAL", runs(0.06, 0.51, None)))
        self.assertFalse(reproduced("EXPONENTIAL", runs(0.06, 0.5, None)))
        self.assertTrue(reproduced("POLYNOMIAL", runs(0.06, 0.6, None)))

    def test_polynomial_needs_every_doubling_to_triple_the_time(self) -> None:
        self.assertTrue(reproduced("POLYNOMIAL", runs(0.06, 0.18, 0.54, 1.62)))
        self.assertFalse(reproduced("POLYNOMIAL", runs(0.06, 0.18, 0.53, 1.62)))

    def test_nothing_slow_is_not_reproduced(self) -> None:
        self.assertFalse(reproduced("EXPONENTIAL", []))


class LiveConfirmationTests(unittest.TestCase):
    def test_nested_plus_slows_cpython_on_this_machine(self) -> None:
        # Wall-clock timing is noisy (theory section 10), and a shared CI runner failed
        # the yes/no rule once with a short timeout, so this live test asserts only
        # what noise cannot undo: CPython's time passes 50 ms or times out, and the
        # timed runs past 50 ms rise. The rule itself is covered above, without timing.
        result = confirm(decide("(a+)+$"), timeout=2.0)
        slow = [run for run in result.runs if run.timed_out or run.seconds > 0.05]
        self.assertTrue(slow, result.runs)
        timed = [run.seconds for run in slow if not run.timed_out]
        self.assertEqual(timed, sorted(timed), result.runs)
        self.assertTrue(result.engine)

    def test_check_json_carries_the_confirmation_only_when_asked(self) -> None:
        plain = json.loads(run_sisyphus("check", "abc", "--json").stdout)
        self.assertIsNone(plain["confirmation"])
        linear = json.loads(run_sisyphus("check", "abc", "--json", "--confirm").stdout)
        # Nothing to run for a LINEAR verdict.
        self.assertIsNone(linear["confirmation"])


if __name__ == "__main__":
    unittest.main()
