"""Check the actual output bytes, before newline translation or JSON parsing."""

from __future__ import annotations

import json
import unittest

from tests.cli_support import run_raw


class DeterminismTests(unittest.TestCase):
    def test_both_streams_are_identical_across_interpreters_with_different_hash_seeds(self):
        pattern = "\t\u00e9\0\U0001f33f["
        data = (pattern + "\r\n").encode("utf-8")
        for options in ((), ("--json",)):
            with self.subTest(options=options):
                results = [
                    run_raw("check", "--stdin", *options, data=data, hash_seed=seed)
                    for seed in (0, 1, 20261219)
                ]
                for result in results:
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, results[0].stdout)
                    self.assertEqual(result.stderr, results[0].stderr)
                    self.assertTrue((result.stdout + result.stderr).isascii())
                    self.assertNotIn(b"\x1b", result.stdout + result.stderr)
                    self.assertNotIn(b"Traceback", result.stdout + result.stderr)
                if options:
                    self.assertEqual(result.stderr, b"")
                    obj = json.loads(result.stdout)
                    self.assertEqual(obj["pattern"], pattern)
                    self.assertEqual(obj["error"]["position"], 4)
                else:
                    self.assertEqual(result.stdout, b"")
                    self.assertIn(br"\t\xe9\x00\U0001f33f[", result.stderr)
                    self.assertIn(b"^ position 4", result.stderr)
