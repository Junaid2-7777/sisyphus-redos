"""Check both sides of each user input limit before any performance work.

Expected counts come from docs/02 section 9 and the instruction listing in
docs/05 section 4.3. The test only compiles patterns, never matches them.
"""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from sisyphus import cli
from tests.cli_support import run_sisyphus


class InputLimitTests(unittest.TestCase):
    def assert_boundary(self, name, patterns, position=None):
        below, at, above = patterns
        for pattern in (below, at):
            self.assertIsNone(cli._validate(pattern, "", "search").error)
        error = cli._validate(above, "", "search").error
        self.assertEqual(error.kind, "too_large")
        self.assertEqual(error.limit, name)
        self.assertEqual(error.position, position)

    def test_length_is_counted_in_characters(self):
        self.assert_boundary("pattern length", ["\U00010000" * n for n in (9999, 10000, 10001)])

    def test_first_excess_group_is_at_offset_200(self):
        self.assert_boundary("nesting depth", ["(" * n + ")" * n for n in (199, 200, 201)], 200)

    def test_exact_program_size_includes_the_final_match(self):
        # Each optional literal takes five instructions. Add 3, 4 or 5 single
        # literals and MATCH to 19,995 to bracket the limit of 20,000.
        self.assert_boundary("program size", ["a?" * 3999 + "x" * n for n in (3, 4, 5)])

    def test_five_megabyte_file_omits_an_unavailable_pattern_instead_of_claiming_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.txt"
            path.write_bytes(b"x" * 5_000_000)
            result = run_sisyphus("check", "--pattern-file", str(path), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "")
        data = json.loads(result.stdout)
        self.assertIsNone(data["pattern"])
        self.assertEqual(data["outcome"], "REJECTED")
        self.assertEqual(data["error"]["kind"], "too_large")
        self.assertEqual(data["error"]["limit"], "pattern length")
        self.assertIn("at least 10,001", data["error"]["message"])

    def test_fully_read_oversize_pattern_is_preserved_for_json(self):
        result = run_sisyphus("check", "--stdin", "--json", data=b"x" * 10001 + b"\n")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "")
        data = json.loads(result.stdout)
        self.assertEqual(data["pattern"], "x" * 10001)
        self.assertEqual(data["error"]["message"], "pattern length is 10,001, the limit is 10,000")
