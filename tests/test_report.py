"""The text format and exit table follow docs/02 sections 6 and 7."""

from __future__ import annotations

import unittest

from sisyphus import cli, report
from sisyphus.errors import RegexSyntaxError
from sisyphus.measure import Point
from sisyphus.verdict import Verdict


class TextReportTests(unittest.TestCase):
    def test_ascii_report_escapes_control_characters_and_keeps_the_mode(self):
        result = Verdict("a\\b\n\0\x1b\u202e\udfff", "match", "ms", "LINEAR")
        self.assertEqual(report.render_text(result).splitlines(), [
            r"pattern   a\b\n\x00\x1b\u202e\udfff",
            "mode      match",
            "flags     ms",
            "verdict   LINEAR",
        ])

    def test_rejection_points_at_the_original_character_after_escaping(self):
        result = Verdict(
            "\t)", "search", "", "REJECTED",
            error=RegexSyntaxError("unbalanced parenthesis", 1),
        )
        self.assertEqual(report.render_text(result).splitlines(), [
            "error: syntax: unbalanced parenthesis",
            r"  \t)",
            "    ^ position 1",
        ])

    def test_empty_pattern_is_visible_and_unproven_has_a_reason(self):
        result = Verdict("", "search", "", "UNPROVEN", reason="too many paths")
        text = report.render_text(result)
        self.assertIn("pattern   ''", text)
        self.assertIn("verdict   UNPROVEN", text)
        self.assertIn("too many paths", text)
        self.assertNotIn("LINEAR", text)

    def test_degree_and_note_are_both_visible_and_counts_have_separators(self):
        result = Verdict(
            "sample", "fullmatch", "", "POLYNOMIAL", degree=2,
            measurements=(Point(1, 9, 1000), Point(2, 18, 4000)), note="a note\n",
        )
        text = report.render_text(result)
        self.assertIn("POLYNOMIAL", text)
        self.assertIn("degree 2", text)
        self.assertIn("1,000", text)
        self.assertIn("4,000", text)
        self.assertIn(r"a note\n", text)
        self.assertNotIn("\x1b", text)
        self.assertEqual(report.render_text(result), text)

    def test_ratio_is_visible(self):
        result = Verdict("sample", "match", "", "EXPONENTIAL", growth_ratio=2.125)
        self.assertIn("ratio 2.125", report.render_text(result))


class ExitCodeTests(unittest.TestCase):
    def test_threshold_changes_only_the_polynomial_row(self):
        for outcome, default, higher in (
            ("LINEAR", 0, 0), ("POLYNOMIAL", 1, 0), ("EXPONENTIAL", 1, 1),
            ("REJECTED", 2, 2), ("UNPROVEN", 3, 3),
        ):
            with self.subTest(outcome=outcome):
                self.assertEqual(cli.exit_code(outcome), default)
                self.assertEqual(cli.exit_code(outcome, "polynomial"), default)
                self.assertEqual(cli.exit_code(outcome, "exponential"), higher)

    def test_unknown_label_never_means_success(self):
        with self.assertRaises(ValueError):
            cli.exit_code("unknown")
