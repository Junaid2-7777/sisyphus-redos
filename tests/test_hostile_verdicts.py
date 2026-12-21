"""Rows of docs/06-test-plan.md section 5 that need a verdict, not only validation.
Expected values are the table's own."""

from __future__ import annotations

import json
import tempfile
import unittest

from sisyphus.verdict import LINEAR, decide
from tests.cli_support import run_sisyphus


class HostileVerdictTests(unittest.TestCase):
    def test_empty_and_single_space_are_linear(self) -> None:
        result = run_sisyphus("check", "")
        self.assertEqual(result.returncode, 0)
        self.assertIn("verdict   LINEAR", result.stdout)
        self.assertEqual(decide(" ").outcome, LINEAR)

    def test_empty_groups_and_alternatives_get_a_verdict(self) -> None:
        for pattern in ("()", "(?:)", "(|)", "()*", "(()|())*"):
            with self.subTest(pattern=pattern):
                self.assertNotEqual(decide(pattern).outcome, "REJECTED")

    def test_scan_on_an_empty_directory_reports_zero_files(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            result = run_sisyphus("scan", root)
        self.assertEqual(result.returncode, 0)
        self.assertIn("0 files", result.stdout)

    def test_max_steps_one_makes_a_positive_verdict_a_budget_stop(self) -> None:
        data = json.loads(run_sisyphus("check", "(a+)+$", "--json", "--max-steps", "1").stdout)
        self.assertEqual(data["outcome"], "UNPROVEN")
        self.assertIn("measurement budget", data["explanation"]["summary"])

    def test_search_and_fullmatch_get_separate_verdicts(self) -> None:
        self.assertEqual(decide("\\s+$", "", "search").outcome, "POLYNOMIAL")
        self.assertEqual(decide("\\s+$", "", "fullmatch").outcome, LINEAR)


if __name__ == "__main__":
    unittest.main()
