"""The textbook corpus: every row of corpus/textbook.json gets its expected verdict from
``verdict.decide`` (docs/06-test-plan.md sections 4.7 and 6.3).

Where expected values come from: each row's ``source`` field. The classes are those of
the test plan's table, measured on CPython in docs/10-experiments.md; the two rows the
table leaves open (``a*a*a*a*$`` "degree 4 or 5" and ``(.*a){8}$`` "high degree") were
measured on the reference matcher by hand-built attack strings and the rule of
docs/04-theory.md section 9, recorded in docs/10-experiments.md section 9. None was
obtained by running ``sisyphus.verdict``.

This module is slow by design: every row is a full analysis and measurement, up to the
total step budget of 5,000,000 per pattern.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from typing import Dict, List

from sisyphus.verdict import decide

CORPUS = Path(__file__).resolve().parent.parent / "corpus" / "textbook.json"

FIELDS = {"pattern", "mode", "flags", "outcome", "degree", "reason", "source"}
MODES = {"search", "match", "fullmatch"}
# docs/02-product-spec.md section 3.
REASONS = {"analysis budget", "too many paths", "no witness", "measurement budget"}
OUTCOMES = {"LINEAR", "POLYNOMIAL", "EXPONENTIAL", "UNPROVEN", "REJECTED"}


def load_rows() -> List[Dict[str, object]]:
    with open(CORPUS, encoding="utf-8") as corpus:
        return json.load(corpus)


class TextbookCorpusTests(unittest.TestCase):
    def test_rows_are_well_formed(self) -> None:
        rows = load_rows()
        # docs/06-test-plan.md section 6.3 has seventeen rows.
        self.assertEqual(len(rows), 17)
        seen = set()
        for row in rows:
            with self.subTest(pattern=row.get("pattern"), mode=row.get("mode")):
                self.assertEqual(set(row), FIELDS)
                self.assertIn(row["mode"], MODES)
                self.assertIn(row["outcome"], OUTCOMES)
                if row["outcome"] == "POLYNOMIAL":
                    self.assertIsInstance(row["degree"], int)
                    self.assertGreaterEqual(row["degree"], 2)
                else:
                    self.assertIsNone(row["degree"])
                if row["outcome"] == "UNPROVEN":
                    self.assertIn(row["reason"], REASONS)
                else:
                    self.assertIsNone(row["reason"])
                self.assertTrue(row["source"])
                key = (row["pattern"], row["mode"], row["flags"])
                self.assertNotIn(key, seen)
                seen.add(key)

    def test_each_row_gets_its_verdict(self) -> None:
        for row in load_rows():
            with self.subTest(pattern=row["pattern"], mode=row["mode"]):
                verdict = decide(row["pattern"], row["flags"], row["mode"])
                self.assertEqual(verdict.outcome, row["outcome"])
                if row["outcome"] == "POLYNOMIAL":
                    self.assertEqual(verdict.degree, row["degree"])
                self.assertEqual(verdict.reason, row["reason"])


if __name__ == "__main__":
    unittest.main()
