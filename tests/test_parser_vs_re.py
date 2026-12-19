"""The parser against CPython's ``re.compile``: the three rules of
docs/03-regex-dialect.md section 1, and fuzz properties F1 and F3 of
docs/06-test-plan.md section 7.

Expected outcomes come only from ``re.compile`` on the running interpreter, corrected
by the version table in ``tests/support.py``, and, for F3, from the generator that
built the tree. Nothing is taken from the parser's own output.

The generator does not know that CPython rewrites some alternations (merging ``a|b``
into one set, moving a shared first item in front; docs/03-regex-dialect.md section
2.3.1). F3 therefore accepts a parsed tree that differs from the generated one only
when CPython's own parse tree, compared as in ``tests/test_parser_branches.py``, also
differs from the generated tree and agrees with the parsed one.

Each test runs a whole family of inputs and fails once, listing the shortest input
for each distinct kind of failure, each line ready to paste into a regression test.
``SISYPHUS_FUZZ`` sets the iteration count of each random family.
"""

from __future__ import annotations

import random
import traceback
import unittest
from typing import Dict, List, NamedTuple, Optional, Tuple

from sisyphus.errors import PatternError, SisyphusError
from sisyphus.limits import MAX_PATTERN_LENGTH
from sisyphus.parser import parse
from sisyphus.syntax import Node, ParsedPattern
from tests import support
from tests.test_parser_branches import cpython_shape, tree_shape

REPORTED_FAILURES = 20
PATTERN_ERROR_KINDS = ("syntax", "unsupported", "too_large")

# Most inputs run with no flags; this share runs with one of the others.
FLAGGED_SHARE = 0.15
OCCASIONAL_FLAGS = ("ms", "x", "a", "msx", "as")
SEED_FLAGS = ("", "x", "ms", "a")

DEFAULT_PRINTABLE = 10000
DEFAULT_METACHARACTERS = 20000
DEFAULT_UNICODE = 8000
DEFAULT_TREES = 4500
DEFAULT_MUTATIONS = 20000


class Ours(NamedTuple):
    """What ``parse`` did: ``ok``, ``rejected`` (a PatternError) or ``broken``
    (anything F1 forbids)."""

    status: str
    kind: Optional[str] = None
    message: Optional[str] = None
    position: Optional[int] = None
    feature: Optional[str] = None
    parsed: Optional[ParsedPattern] = None
    problem: Optional[str] = None

    def describe(self) -> str:
        if self.status == "ok":
            return "accepted"
        if self.status == "rejected":
            return "%s(%r, position=%r)" % (self.kind, self.message, self.position)
        return "broken: %s" % self.problem


def run_parse(pattern: str, flags: str) -> Ours:
    try:
        parsed = parse(pattern, flags)
    except PatternError as err:
        return Ours("rejected", err.kind, err.message, err.position, err.feature)
    except SisyphusError as err:
        return Ours("broken", problem="%s that is not a PatternError: %s" % (
            type(err).__name__, err))
    except Exception as err:  # F1: any other exception is the failure being hunted.
        frame = traceback.extract_tb(err.__traceback__)[-1]
        return Ours("broken", problem="%s: %s at %s:%d" % (
            type(err).__name__, err, frame.filename.replace("\\", "/").split("/")[-1],
            frame.lineno))
    if not isinstance(parsed, ParsedPattern):
        return Ours("broken", problem="returned %r" % (type(parsed).__name__,))
    return Ours("ok", parsed=parsed)


def rewritten_by_cpython(pattern: str, flags: str, generated: Node, parsed: Node) -> bool:
    """Whether CPython's parse of ``pattern`` proves the generated tree is not what
    CPython builds, and matches the parsed tree instead."""
    expected, probes = cpython_shape(pattern, flags)
    return tree_shape(generated, probes) != expected and tree_shape(parsed, probes) == expected


class FailureLog:
    """Failures grouped by signature, keeping the shortest pattern for each."""

    def __init__(self) -> None:
        self.total = 0
        self.examples: Dict[Tuple, Tuple[str, str, str]] = {}

    def add(self, signature: Tuple, pattern: str, flags: str, detail: str) -> None:
        self.total += 1
        kept = self.examples.get(signature)
        if kept is None or len(pattern) < len(kept[0]):
            self.examples[signature] = (pattern, flags, detail)

    def report(self, inputs: int) -> str:
        lines = [
            "%d of %d inputs failed, %d distinct; shortest of each, first %d:"
            % (self.total, inputs, len(self.examples), REPORTED_FAILURES)
        ]
        for pattern, flags, detail in list(self.examples.values())[:REPORTED_FAILURES]:
            lines.append("  pattern=%r flags=%r  %s" % (pattern, flags, detail))
        return "\n".join(lines)


def check_f1(pattern: str, ours: Ours) -> Optional[Tuple[Tuple, str]]:
    if ours.status == "broken":
        return ("F1", ours.problem.split(":")[0]), "F1 " + ours.describe()
    if ours.status == "rejected":
        if ours.kind not in PATTERN_ERROR_KINDS:
            return ("F1 kind", ours.kind), "F1 unknown kind: " + ours.describe()
        if ours.position is not None and not 0 <= ours.position <= len(pattern):
            return ("F1 position",), "F1 position outside the pattern: " + ours.describe()
    return None


def check_against_re(pattern: str, flags: str, ours: Ours) -> Optional[Tuple[Tuple, str]]:
    """Rules R1 to R3, with the version table applied. None when they hold."""
    expected = support.expectation(pattern, flags)
    theirs = expected.outcome
    note = " [version row: %s]" % expected.row if expected.row else ""
    detail = "re=%r sisyphus=%s%s" % (tuple(theirs), ours.describe(), note)
    if not expected.exact:
        # A version row says this re is not the authority here: only R1 holds.
        if theirs.status != "ok" and ours.status == "ok":
            return ("R1", theirs.message), "R1 re rejects, sisyphus accepts: " + detail
        return None
    if theirs.status == "ok":
        if ours.status == "rejected" and ours.kind == "syntax":
            return ("R3", ours.message), "R3 re accepts, sisyphus says syntax: " + detail
        return None
    if ours.status == "ok":
        return ("R1", theirs.message), "R1 re rejects, sisyphus accepts: " + detail
    if len(pattern) > MAX_PATTERN_LENGTH:
        return None  # Rejected as too large before parsing, by design.
    if ours.kind != "syntax":
        return ("R2 kind", theirs.message, ours.kind), "R2 not a syntax error: " + detail
    if ours.message != theirs.message:
        return ("R2 message", theirs.message, ours.message), "R2 message: " + detail
    if theirs.status != "overflow" and ours.position != theirs.position:
        return ("R2 position", theirs.message), "R2 position: " + detail
    return None


def check_pattern(log: FailureLog, pattern: str, flags: str) -> None:
    ours = run_parse(pattern, flags)
    for found in (check_f1(pattern, ours), check_against_re(pattern, flags, ours)):
        if found is not None:
            signature, detail = found
            log.add(signature, pattern, flags, detail)


def pick_flags(rng: random.Random) -> str:
    if rng.random() < FLAGGED_SHARE:
        return rng.choice(OCCASIONAL_FLAGS)
    return ""


class VersionTableTests(unittest.TestCase):
    def test_version_table_matches_this_interpreter(self):
        # Each row's example must behave on this interpreter as the row says. A
        # failure here means the table is wrong for this version, not the parser.
        for row in support.VERSION_TABLE:
            with self.subTest(row.construct):
                self.assertEqual(support.re_outcome(row.example), row.expected_example())

    def test_misplaced_flags_are_held_to_the_311_error_on_every_version(self):
        rebuilt = support.expectation("a(?s)b")
        self.assertEqual(
            rebuilt.outcome,
            support.ReOutcome("error", "global flags not at the start of the expression", 1),
        )
        self.assertTrue(rebuilt.exact)


class ParserAgreesWithReTests(unittest.TestCase):
    """R1 to R3 and F1 on every family of inputs."""

    def run_family(self, inputs: List[Tuple[str, str]]) -> None:
        log = FailureLog()
        for pattern, flags in inputs:
            check_pattern(log, pattern, flags)
        if log.total:
            self.fail(log.report(len(inputs)))

    def test_seed_patterns_and_every_truncation(self):
        inputs = []
        for seed in support.SEED_PATTERNS:
            for prefix in support.truncations(seed):
                for flags in SEED_FLAGS:
                    inputs.append((prefix, flags))
        self.run_family(inputs)

    def test_numbers_beyond_the_int_conversion_limit(self):
        self.run_family([(pattern, "") for pattern in support.long_digit_patterns()])

    def test_random_printable_strings(self):
        rng = random.Random(support.FUZZ_SEED + 1)
        count = support.fuzz_count(DEFAULT_PRINTABLE)
        self.run_family(
            [(support.random_printable(rng), pick_flags(rng)) for _ in range(count)]
        )

    def test_random_metacharacter_strings(self):
        rng = random.Random(support.FUZZ_SEED + 2)
        count = support.fuzz_count(DEFAULT_METACHARACTERS)
        self.run_family(
            [(support.random_metacharacters(rng), pick_flags(rng)) for _ in range(count)]
        )

    def test_random_unicode_strings_with_nul_and_surrogates(self):
        rng = random.Random(support.FUZZ_SEED + 3)
        count = support.fuzz_count(DEFAULT_UNICODE)
        self.run_family(
            [(support.random_unicode(rng), pick_flags(rng)) for _ in range(count)]
        )

    def test_mutated_seed_and_generated_patterns(self):
        rng = random.Random(support.FUZZ_SEED + 6)
        count = support.fuzz_count(DEFAULT_MUTATIONS)
        bases = list(support.SEED_PATTERNS)
        bases += [pattern for pattern, _, _ in printed_trees() if len(pattern) <= 80]
        inputs = []
        for _ in range(count):
            inputs.append((support.mutate(rng, rng.choice(bases)), pick_flags(rng)))
        self.run_family(inputs)

    def test_printed_random_trees(self):
        self.run_family([(pattern, flags) for pattern, flags, _ in printed_trees()])


class RoundTripTests(unittest.TestCase):
    """F3: parsing a printed tree gives back the tree the generator built."""

    def test_parse_of_printed_tree_equals_the_tree(self):
        log = FailureLog()
        cases = printed_trees()
        for pattern, flags, generated in cases:
            if len(pattern) > MAX_PATTERN_LENGTH:
                continue
            ours = run_parse(pattern, flags)
            if ours.status != "ok":
                log.add(("F3 not accepted", ours.kind, ours.message), pattern, flags,
                        "F3 printed tree not accepted: " + ours.describe())
                continue
            parsed = ours.parsed
            if parsed.tree != generated.tree and not rewritten_by_cpython(
                pattern, flags, generated.tree, parsed.tree
            ):
                expected_part, actual_part = first_difference(generated.tree, parsed.tree)
                log.add(
                    ("F3 tree", type(expected_part).__name__, type(actual_part).__name__),
                    pattern, flags,
                    "F3 tree differs at expected=%s parsed=%s"
                    % (short_repr(expected_part), short_repr(actual_part)),
                )
                continue
            facts = (parsed.flags, parsed.group_count, parsed.group_names)
            wanted = (generated.flags, generated.group_count, generated.group_names)
            if facts != wanted:
                log.add(("F3 facts",), pattern, flags,
                        "F3 (flags, group_count, group_names) expected=%r parsed=%r"
                        % (wanted, facts))
        if log.total:
            self.fail(log.report(len(cases)))


_PRINTED_TREES: List[Tuple[str, str, support.GeneratedPattern]] = []


def printed_trees() -> List[Tuple[str, str, support.GeneratedPattern]]:
    """The generated corpus, printed once and shared by the two tests that use it."""
    if not _PRINTED_TREES:
        count = support.fuzz_count(DEFAULT_TREES)
        rng = random.Random(support.FUZZ_SEED + 4)
        for generated in support.generate_patterns(support.FUZZ_SEED + 5, count):
            pattern, flags = support.print_generated(generated, rng)
            _PRINTED_TREES.append((pattern, flags, generated))
    return _PRINTED_TREES


def first_difference(expected: object, actual: object) -> Tuple[object, object]:
    """The smallest pair of corresponding subtrees that differ."""
    while True:
        if type(expected) is not type(actual):
            return expected, actual
        children = [
            (left, right)
            for left, right in zip(child_nodes(expected), child_nodes(actual))
            if left != right
        ]
        same_shape = len(child_nodes(expected)) == len(child_nodes(actual))
        if not children or not same_shape or own_fields(expected) != own_fields(actual):
            return expected, actual
        expected, actual = children[0]


def child_nodes(node: object) -> Tuple:
    for name in ("items", "options"):
        if hasattr(node, name):
            return tuple(getattr(node, name))
    if hasattr(node, "body"):
        return (node.body,)
    return ()


def own_fields(node: object) -> Tuple:
    return tuple(
        getattr(node, name)
        for name in ("charset", "min", "max", "greedy", "index", "name", "kind")
        if hasattr(node, name)
    )


def short_repr(node: object, limit: int = 300) -> str:
    text = repr(node)
    return text if len(text) <= limit else text[: limit - 3] + "..."


if __name__ == "__main__":
    unittest.main()
