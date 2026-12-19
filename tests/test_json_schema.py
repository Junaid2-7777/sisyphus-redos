"""Check presentation against the schema in docs/02 section 8.

These are records assembled by hand. The labels, counts and notes are input
to the formatter. No classifier provides the expected values.
"""

from __future__ import annotations

import json
import unittest

from sisyphus import __version__, report
from sisyphus.errors import RegexSyntaxError, TooLarge, UnsupportedFeature
from sisyphus.measure import Point
from sisyphus.verdict import Verdict


KEYS = [
    "schema_version", "tool_version", "pattern", "mode", "flags", "outcome",
    "degree", "growth_ratio", "witness", "measurements", "explanation",
    "error", "confirmation",
]


class SchemaTests(unittest.TestCase):
    def test_key_order_defaults_and_version(self):
        for outcome, fields in (
            ("LINEAR", {}),
            ("POLYNOMIAL", {"degree": 2}),
            ("EXPONENTIAL", {"growth_ratio": 2.0}),
            ("UNPROVEN", {"reason": "analysis budget"}),
            ("REJECTED", {"error": UnsupportedFeature("lookahead", 0)}),
        ):
            with self.subTest(outcome=outcome):
                result = Verdict("sample", "match", "ms", outcome, **fields)
                data = json.loads(report.render_json(result))
                self.assertEqual(list(data), KEYS)
                self.assertIs(type(data["schema_version"]), int)
                self.assertEqual(data["schema_version"], 1)
                self.assertEqual(data["tool_version"], __version__)
                self.assertEqual(data["pattern"], "sample")
                self.assertEqual(data["mode"], "match")
                self.assertEqual(data["flags"], "ms")
                self.assertEqual(data["outcome"], outcome)
                self.assertEqual(data["degree"], fields.get("degree"))
                self.assertEqual(data["growth_ratio"], fields.get("growth_ratio"))
                self.assertIsNone(data["witness"])
                self.assertEqual(data["measurements"], [])
                self.assertEqual(data["error"] is None, outcome != "REJECTED")
                self.assertIsNone(data["confirmation"])

    def test_json_round_trip_is_ascii_and_stable(self):
        pattern = "'\"\\\n\0\t\x1b\u2028\U0001f33f\ud800"
        result = Verdict(pattern, "fullmatch", "", "LINEAR")
        output = report.render_json(result)
        self.assertTrue(output.isascii())
        self.assertEqual(output.splitlines(), [output])
        self.assertEqual(json.loads(output)["pattern"], pattern)
        self.assertEqual(report.render_json(result), output)

    def test_measurements_are_ordered_numbers_not_display_strings(self):
        points = (Point(2, 10, 1040), Point(3, 15, 2340))
        result = Verdict("sample", "match", "", "POLYNOMIAL", degree=2, measurements=points)
        data = json.loads(report.render_json(result))
        self.assertEqual(data["degree"], 2)
        self.assertIs(type(data["degree"]), int)
        self.assertEqual(data["measurements"], [
            {"n": 2, "length": 10, "steps": 1040},
            {"n": 3, "length": 15, "steps": 2340},
        ])
        for point in data["measurements"]:
            self.assertEqual(list(point), ["n", "length", "steps"])
            self.assertTrue(all(type(value) is int for value in point.values()))

    def test_ratio_keeps_precision(self):
        result = Verdict("sample", "search", "", "EXPONENTIAL", growth_ratio=2.125875)
        self.assertEqual(json.loads(report.render_json(result))["growth_ratio"], 2.125875)

    def test_reason_is_visible_even_when_there_are_no_measurements(self):
        result = Verdict("", "search", "", "UNPROVEN", reason="analysis budget")
        data = json.loads(report.render_json(result))
        self.assertEqual(data["explanation"], {"summary": "analysis budget", "spans": []})
        self.assertEqual(list(data["explanation"]), ["summary", "spans"])

    def test_all_rejection_kinds_have_the_same_error_keys(self):
        cases = (
            (RegexSyntaxError("unbalanced parenthesis", 1),
             ["syntax", "unbalanced parenthesis", 1, None, None]),
            (UnsupportedFeature("lookahead", 1),
             ["unsupported", "lookahead", 1, "lookahead", None]),
            (TooLarge("nesting depth", 201, 200, 200),
             ["too_large", "nesting depth is 201, the limit is 200", 200, None, "nesting depth"]),
        )
        for error, values in cases:
            with self.subTest(kind=values[0]):
                result = Verdict("sample", "search", "", "REJECTED", error=error)
                data = json.loads(report.render_json(result))
                self.assertEqual(data["outcome"], "REJECTED")
                self.assertEqual(list(data["error"]), ["kind", "message", "position", "feature", "limit"])
                self.assertEqual(list(data["error"].values()), values)
