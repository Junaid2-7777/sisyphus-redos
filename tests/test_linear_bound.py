"""The empirical check on LINEAR proofs: docs/06-test-plan.md section 4.8.

For every LINEAR verdict in the safe and textbook corpora, pump strings at lengths n
and 4n must satisfy steps(4n) <= 4.6 * steps(n) + c on the reference matcher, which
does not depend on the analysis. This cannot prove linearity; it checks that the proof
was applied to the right automaton.
"""

from __future__ import annotations

import json
import os
import unittest

from sisyphus import matcher
from sisyphus.parser import parse
from sisyphus.program import build_program
from sisyphus.verdict import LINEAR, decide

ROOT = os.path.join(os.path.dirname(__file__), os.pardir, "corpus")
PUMPS = ("a", "b", "x", "Z", "0", "1", " ", "-", ".", "/", ",", "@", "\"", "'", "\\",
         "ab", "a.", "a,", "a ", "a-", "1.", "1,", "\\a", "a@")
SUFFIXES = ("", "!", "\n")
SHORT, LONG = 50, 200
FACTOR, CONSTANT = 4.6, 100


def linear_entries():
    for name in ("safe.json", "textbook.json"):
        with open(os.path.join(ROOT, name), encoding="utf-8") as stream:
            for entry in json.load(stream):
                if decide(entry["pattern"], entry["flags"], entry["mode"]).outcome == LINEAR:
                    yield entry


class LinearBoundTests(unittest.TestCase):
    def test_steps_grow_at_most_linearly(self) -> None:
        checked = 0
        for entry in linear_entries():
            program = build_program(parse(entry["pattern"], entry["flags"]))
            for pump in PUMPS:
                for suffix in SUFFIXES:
                    short = matcher.run(program, pump * SHORT + suffix, entry["mode"]).steps
                    long = matcher.run(program, pump * LONG + suffix, entry["mode"]).steps
                    with self.subTest(pattern=entry["pattern"], pump=pump, suffix=suffix):
                        self.assertLessEqual(long, FACTOR * short + CONSTANT)
                    checked += 1
        self.assertGreater(checked, 0)

    def test_the_bound_rejects_a_quadratic_pattern(self) -> None:
        # \s+$ under search is quadratic (docs/02 section 4), so the check must fail it.
        program = build_program(parse("\\s+$"))
        short = matcher.run(program, " " * SHORT + "!", "search").steps
        long = matcher.run(program, " " * LONG + "!", "search").steps
        self.assertGreater(long, FACTOR * short + CONSTANT)


if __name__ == "__main__":
    unittest.main()
