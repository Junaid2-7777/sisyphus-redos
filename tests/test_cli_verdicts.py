"""`check` and the prompt report the decision procedure's verdict, with the witness.

Where expected values come from: the outcomes are those of the textbook corpus
(corpus/textbook.json, measured in docs/10-experiments.md); the witness of (a+)+$ in
search mode is the hand-derived candidate of tests/test_witness.py (prefix "", pump
"aa", suffix "b"); that the witness fails is checked with CPython's re.
"""

from __future__ import annotations

import json
import re
import unittest

from tests.cli_support import run_sisyphus


class CheckVerdictTests(unittest.TestCase):
    def test_nested_plus_is_exponential_with_its_witness(self) -> None:
        result = run_sisyphus("check", "(a+)+$", "--json")
        self.assertEqual(result.returncode, 1)
        data = json.loads(result.stdout)
        self.assertEqual(data["outcome"], "EXPONENTIAL")
        witness = data["witness"]
        self.assertEqual(
            (witness["prefix"], witness["pumps"], witness["bridges"], witness["suffix"]),
            ("", ["aa"], [], "b"),
        )
        self.assertEqual(witness["python"], "'aa' * n + 'b'")
        for n in range(1, 6):
            self.assertIsNone(re.search("(a+)+$", "aa" * n + "b"))
        self.assertTrue(data["measurements"])

    def test_text_report_shows_the_attack(self) -> None:
        result = run_sisyphus("check", "(a+)+$")
        self.assertEqual(result.returncode, 1)
        self.assertIn("verdict   EXPONENTIAL", result.stdout)
        self.assertIn("attack    'aa' * n + 'b'", result.stdout)

    def test_trailing_whitespace_is_quadratic_and_fail_on_decides_the_exit(self) -> None:
        result = run_sisyphus("check", "\\s+$", "--json")
        data = json.loads(result.stdout)
        self.assertEqual((data["outcome"], data["degree"]), ("POLYNOMIAL", 2))
        self.assertEqual(result.returncode, 1)
        relaxed = run_sisyphus("check", "\\s+$", "--fail-on", "exponential")
        self.assertEqual(relaxed.returncode, 0)

    def test_unambiguous_pattern_is_linear(self) -> None:
        result = run_sisyphus("check", "\\s+$", "--mode", "fullmatch", "--json")
        data = json.loads(result.stdout)
        self.assertEqual((data["outcome"], data["witness"]), ("LINEAR", None))
        self.assertEqual(result.returncode, 0)

    def test_unproven_keeps_its_reason(self) -> None:
        # Open question T1: (a+)+ without an anchor ends UNPROVEN, "no witness".
        result = run_sisyphus("check", "(a+)+", "--json")
        data = json.loads(result.stdout)
        self.assertEqual(data["outcome"], "UNPROVEN")
        self.assertIn("no witness", data["explanation"]["summary"])
        self.assertEqual(result.returncode, 3)

    def test_non_ascii_attack_is_escaped(self) -> None:
        # The pump of (é+)+$ is two é; output stays ASCII (AGENTS.md robustness 6).
        result = run_sisyphus("check", "(\u00e9+)+$")
        self.assertEqual(result.returncode, 1)
        self.assertIn("'\\xe9\\xe9' * n", result.stdout)


class PromptVerdictTests(unittest.TestCase):
    def test_prompt_reports_the_verdict(self) -> None:
        result = run_sisyphus(data=b"(a+)+$\n:quit\n")
        self.assertIn("verdict   EXPONENTIAL", result.stdout)


if __name__ == "__main__":
    unittest.main()
