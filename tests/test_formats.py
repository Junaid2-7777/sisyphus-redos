"""Small, bounded formats have a hand-labelled match and near miss apiece.

Check the fixture labels with CPython before using its spans as the oracle.
All strings are examples of spelling rules, not data from real accounts.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest

from sisyphus.matcher import run
from sisyphus.parser import parse
from sisyphus.program import build_program

FORMATS = Path(__file__).resolve().parents[1] / "corpus" / "formats.json"


def examples() -> list[dict[str, str]]:
    return json.loads(FORMATS.read_text(encoding="utf-8"))


class FormatTests(unittest.TestCase):
    def test_sixty_distinct_formats_with_contrasting_examples(self):
        rows = examples()
        self.assertGreaterEqual(len(rows), 60)
        for key in ("name", "pattern"):
            self.assertEqual(len({row[key] for row in rows}), len(rows))
        for row in rows:
            with self.subTest(name=row["name"]):
                self.assertEqual(set(row), {"name", "pattern", "match", "miss"})
                compiled = re.compile(row["pattern"])
                self.assertIsNotNone(compiled.fullmatch(row["match"]))
                self.assertIsNone(compiled.fullmatch(row["miss"]))

    def test_matches_and_capture_spans_against_cpython(self):
        for row in examples():
            with self.subTest(name=row["name"]):
                compiled = re.compile(row["pattern"])
                program = build_program(parse(row["pattern"]))
                for field in ("match", "miss"):
                    text = row[field]
                    expected = compiled.fullmatch(text)
                    found = run(program, text, mode="fullmatch").match
                    if expected is None:
                        self.assertIsNone(found)
                    else:
                        self.assertIsNotNone(found)
                        self.assertEqual(found.span, expected.span())
                        spans = tuple(None if span == (-1, -1) else span
                                      for span in expected.regs[1:])
                        self.assertEqual(found.groups, spans)
