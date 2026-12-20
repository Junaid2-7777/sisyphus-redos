"""Every reported mutation must be a single edit with an identifiable test failure."""

from __future__ import annotations

import unittest

from tools import mutate


class MutationTests(unittest.TestCase):
    def test_single_substitution_cannot_drift_or_silently_do_nothing(self):
        self.assertEqual(mutate.replace_one("x > 1", "> 1", ">= 1"), "x >= 1")
        for source, before, after in (("x", "y", "z"), ("xx", "x", "y"), ("x", "x", "x")):
            with self.subTest(source=source), self.assertRaises(ValueError):
                mutate.replace_one(source, before, after)

    def test_only_a_named_failure_counts_as_a_kill(self):
        for name in ("tests.test_sample.Case", "tests.test_sample.Case.test_limit"):
            failure = f"FAIL: test_limit ({name})\nRan 1 test in 0.2s\nFAILED (failures=1)"
            self.assertEqual(mutate.classify(1, failure, 2), "tests.test_sample.Case.test_limit")
        for code, log in ((1, "ERROR: test_import (tests.test_sample.Case)"),
                          (1, "KeyboardInterrupt"), (2, "unrecognized arguments"),
                          (0, "Ran 1 test in 0.2s\nOK"), (0, "Ran 2 tests in 0.2s\nOK (skipped=1)")):
            with self.subTest(log=log), self.assertRaises(RuntimeError):
                mutate.classify(code, log, 2)
        self.assertIsNone(mutate.classify(0, "Ran 2 tests in 0.1s\nOK\n", 2))

    def test_each_experiment_restores_the_source_even_on_failure(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            target = Path(directory) / "sample.py"
            target.write_bytes(b"x = 2\r\n")
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                with mutate.changed(target, "x = 2", "x = 3"):
                    self.assertEqual(target.read_bytes(), b"x = 3\r\n")
                    raise RuntimeError("interrupted")
            self.assertEqual(target.read_bytes(), b"x = 2\r\n")

    def test_sample_size_and_score_account_for_survivors(self):
        rows = [{"detected_by": "tests.module.Case.test_example"}, {"detected_by": None}]
        report = mutate.summarize(rows)
        self.assertEqual(report["sample_size"], 2)
        self.assertEqual(report["detected"], 1)
        self.assertEqual(report["survived"], 1)
        self.assertEqual(report["kill_rate_percent"], 50.0)
        self.assertEqual(report["mutations"], rows)
