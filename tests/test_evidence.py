"""Publish counts only after complete, successful runs of the named checks."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import sys
import unittest
from unittest.mock import patch

from sisyphus.charset import MAX_CODE_POINT
from tools import evidence


class EvidenceTests(unittest.TestCase):
    def test_record_names_the_full_unicode_range_checked_by_the_table_tests(self):
        self.assertEqual(MAX_CODE_POINT, sys.maxunicode)
        with patch.object(evidence, "run_suite", return_value=7), \
                patch.object(sys, "argv", ["evidence"]), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(evidence.main(), 0)
        record = json.loads(out.getvalue())
        self.assertEqual(record["passed"], 7)
        self.assertEqual(record["code_points_per_class"], sys.maxunicode + 1)
        self.assertNotIn("deep_syntax", record)

    def test_only_a_complete_green_run_can_supply_a_count(self):
        def good():
            pass

        def bad():
            self.fail("failure in an example")

        def skipped():
            raise unittest.SkipTest("skipped example")

        for functions, expected in (((), None), ((good, bad), None),
                                    ((good, skipped), None), ((good, good), 2)):
            with self.subTest(expected=expected):
                suite = unittest.TestSuite(unittest.FunctionTestCase(f) for f in functions)
                self.assertEqual(evidence.run_suite(suite, io.StringIO()), expected)

    def test_deep_counts_are_completed_comparisons_per_family(self):
        seen = []
        counts = evidence.compare_syntax(seen.append, seed=9, iterations=3)
        self.assertEqual(counts, {"printable": 3, "metacharacters": 3, "unicode": 3})
        self.assertEqual(len(seen), 9)
        replay = []
        evidence.compare_syntax(replay.append, seed=9, iterations=3)
        self.assertEqual(seen, replay)

    def test_a_failed_comparison_cannot_produce_an_evidence_record(self):
        def fail(pattern):
            raise AssertionError("unexpected result")

        with self.assertRaisesRegex(AssertionError, "unexpected result"):
            evidence.compare_syntax(fail, seed=91, iterations=2)
