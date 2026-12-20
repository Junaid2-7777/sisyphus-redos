"""Print one reproducible JSON record only after all requested checks pass.

Run from the repository root with python -m tools.evidence [--deep]. Test
progress goes to stderr so stdout can be saved verbatim as evidence.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import platform
import random
import sys
from typing import Callable, Optional, TextIO
import unittest

from sisyphus.charset import MAX_CODE_POINT
from tests import support
from tests.test_formats import examples
from tests.test_hostile_input import SyntaxOracle

ROOT = Path(__file__).resolve().parents[1]
DEEP_ITERATIONS = 200_000


def run_suite(suite: unittest.TestSuite, stream: TextIO) -> Optional[int]:
    """Refuse empty, partial or non-passing runs, including unexpected skips."""
    expected = suite.countTestCases()
    result = unittest.TextTestRunner(stream=stream).run(suite)
    if not expected or not result.wasSuccessful() or result.testsRun != expected:
        return None
    if result.skipped or result.expectedFailures:
        return None
    return result.testsRun


def compare_syntax(
    compare: Callable[[str], None], seed: int, iterations: int,
) -> dict[str, int]:
    """Extend the three validation streams from tests.test_hostile_input."""
    totals = {}
    for offset, (name, make) in enumerate((
        ("printable", support.random_printable),
        ("metacharacters", support.random_metacharacters),
        ("unicode", support.random_unicode),
    ), start=500):
        rng = random.Random(seed + offset)
        totals[name] = 0
        for _ in range(iterations):
            compare(make(rng))
            totals[name] += 1
    return totals


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--deep", action="store_true",
                        help="also compare 200,000 inputs per syntax family")
    args = parser.parse_args()
    suite = unittest.TestLoader().discover(str(ROOT))
    passed = run_suite(suite, sys.stderr)
    if passed is None:
        print("Incomplete suite. No evidence written.", file=sys.stderr)
        return 1
    record = {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "passed": passed,
        "seed": support.FUZZ_SEED,
        "fullmatch_formats": len(examples()),
        "code_points_per_class": MAX_CODE_POINT + 1,
    }
    if args.deep:
        print("Comparing syntax and serialized reports...", file=sys.stderr, flush=True)
        counts = compare_syntax(SyntaxOracle().assert_syntax, support.FUZZ_SEED, DEEP_ITERATIONS)
        record["deep_syntax"] = counts
        record["deep_syntax_total"] = sum(counts.values())
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
