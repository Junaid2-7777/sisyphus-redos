"""Patterns from real outages and advisories: docs/06-test-plan.md sections 4.7 and 6.

Each entry's pattern was copied from the primary source in its `source` field (the
fixing commit's patch or the vendor's post-mortem), which shows the pattern was slow.
So the expected value comes from the source: `LINEAR` would be a false proof. A
rejection must name a construct outside the dialect (docs/03-regex-dialect.md section
4). How many entries are found vulnerable, rejected or left `UNPROVEN` is reported in
docs/10-experiments.md, not asserted here, because those counts come from the tool.
"""

from __future__ import annotations

import json
import os
import re
import unittest

from sisyphus.verdict import EXPONENTIAL, LINEAR, POLYNOMIAL, REJECTED, UNPROVEN, decide

CORPUS = os.path.join(os.path.dirname(__file__), os.pardir, "corpus", "incidents.json")
FIELDS = ("what", "pattern", "mode", "flags", "source", "checked", "note")
LETTERS = {"a": re.ASCII, "i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL,
           "u": re.UNICODE, "x": re.VERBOSE}


def load():
    with open(CORPUS, encoding="utf-8") as stream:
        return json.load(stream)


class IncidentCorpusTests(unittest.TestCase):
    def test_at_least_fifteen_sourced_entries(self) -> None:
        entries = load()
        self.assertGreaterEqual(len(entries), 15)
        for entry in entries:
            with self.subTest(what=entry.get("what")):
                self.assertEqual(tuple(entry), FIELDS)
                self.assertTrue(entry["source"].startswith("https://"))
                self.assertRegex(entry["checked"], r"^2026-12-\d\d$")

    def test_every_pattern_is_valid_python(self) -> None:
        # Copied text that CPython cannot compile would mean a transcription error.
        for entry in load():
            with self.subTest(what=entry["what"]):
                flags = 0
                for letter in entry["flags"]:
                    flags |= LETTERS[letter]
                re.compile(entry["pattern"], flags)

    def test_no_incident_is_called_linear(self) -> None:
        for entry in load():
            with self.subTest(what=entry["what"]):
                verdict = decide(entry["pattern"], entry["flags"], entry["mode"])
                self.assertIn(verdict.outcome, (EXPONENTIAL, POLYNOMIAL, UNPROVEN, REJECTED))
                self.assertNotEqual(verdict.outcome, LINEAR)
                if verdict.outcome == REJECTED:
                    self.assertTrue(verdict.error.feature, "rejected without naming a construct")


if __name__ == "__main__":
    unittest.main()
