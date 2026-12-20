"""Patterns that must come out LINEAR: docs/06-test-plan.md sections 4.7 and 6.4.

Each entry's `why` gives the reason it is linear in its mode, from the theory
(docs/04-theory.md section 6: an automaton with finitely many paths per string matches
in linear time). The expected value comes from that reasoning, not from the tool.
"""

from __future__ import annotations

import json
import os
import re
import unittest

from sisyphus.verdict import LINEAR, decide

CORPUS = os.path.join(os.path.dirname(__file__), os.pardir, "corpus", "safe.json")


def load():
    with open(CORPUS, encoding="utf-8") as stream:
        return json.load(stream)


class SafeCorpusTests(unittest.TestCase):
    def test_at_least_sixty_entries_each_with_a_reason(self) -> None:
        entries = load()
        self.assertGreaterEqual(len(entries), 60)
        for entry in entries:
            self.assertEqual(tuple(entry), ("pattern", "mode", "flags", "why"))
            self.assertTrue(entry["why"])
            re.compile(entry["pattern"])

    def test_every_entry_is_proved_linear(self) -> None:
        for entry in load():
            with self.subTest(pattern=entry["pattern"], mode=entry["mode"]):
                verdict = decide(entry["pattern"], entry["flags"], entry["mode"])
                self.assertEqual(verdict.outcome, LINEAR)


if __name__ == "__main__":
    unittest.main()
