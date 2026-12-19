"""The reference matcher against CPython's ``re``: fuzz property F4 of
docs/06-test-plan.md section 7 and the differential test of section 4.3.

For every pattern, every input and each of ``search``, ``match`` and ``fullmatch``,
the matcher must agree with ``re`` on whether there is a match, on the span, and on
the span of every capturing group (``re``'s ``(-1, -1)`` is the matcher's ``None``).

Expected values come only from ``re`` on the running interpreter, called with the same
flags. Nothing is taken from the matcher's own output. Where ``re`` itself changed
between versions, the match version table below says which cases this interpreter's
``re`` cannot judge, wholly or in its group spans. Such cases are counted and shown in
the failure report, never counted as agreement, and the newer CI cells still compare
them in full. The few named tests at the end hold values measured with ``re`` on
CPython 3.10.22, 3.11.17, 3.12.15, 3.13.16 and 3.14.7 and re-check them against the
running ``re``.

Patterns are a curated list (docs/10-experiments.md, docs/03-regex-dialect.md section
7, and shapes chosen to stress loops, captures and anchors) plus trees drawn by
``support.generate_patterns``. Inputs are every short string over characters taken from
the pattern itself, the boundary characters newline, ``!``, ``_`` and ``\\xe9``, and a
few longer seeded strings.

``re`` has no step limit, so a catastrophic pattern could stall the suite. Every case
runs on the matcher first under ``GUARD_BUDGET`` steps; a case that exceeds it is
counted as skipped and ``re`` is not called. The skipped share must stay small, so a
matcher that blows its budget everywhere cannot pass by skipping.

``SISYPHUS_FUZZ`` sets the number of generated patterns, ``SISYPHUS_FUZZ_SEED`` the
seed.
"""

from __future__ import annotations

import itertools
import random
import re
import sys
import unittest
import warnings
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, List, NamedTuple, Optional, Tuple

from sisyphus.limits import MAX_PATTERN_LENGTH
from sisyphus.matcher import BudgetExceeded, run
from sisyphus.parser import parse
from sisyphus.program import Program, build_program
from sisyphus.syntax import (
    NOT_WORD_BOUNDARY,
    Alt,
    Assert,
    Cat,
    Char,
    Group,
    Node,
    Repeat,
)
from tests import support

MODES = ("search", "match", "fullmatch")

# Steps the matcher may take on one case before it is skipped. Every case here is at
# most LONGER_LENGTH characters, where a linear pattern needs a few hundred steps; only
# a pattern that backtracks hard, or a counted loop with a huge minimum, gets near it.
GUARD_BUDGET = 20_000

# After this many cases of one pattern exceed the guard, its remaining cases are
# counted as skipped unrun, so one such pattern cannot spend the guard on every input.
GUARD_HITS_PER_PATTERN = 3

# Most of the cases in a family that may be skipped by the guard.
MAX_SKIPPED_SHARE = 0.02

REPORTED_FAILURES = 10
DEFAULT_GENERATED = 300

# Inputs. CORE_SIZE pattern characters are combined exhaustively up to CORE_LENGTH;
# all pattern characters plus the boundary characters up to FULL_LENGTH; then a few
# seeded longer strings.
CORE_SIZE = 3
CORE_LENGTH = 4
FULL_LENGTH = 2
LONGER_COUNT = 6
LONGER_LENGTH = 8
# A newline, a non-word character, an ASCII word character, and a word character
# only outside ASCII mode, so \b, \B, $ and flag a are all exercised.
BOUNDARY_CHARACTERS = ("\n", "!", "_", "\xe9")

Outcome = Optional[Tuple[Tuple[int, int], Tuple[Optional[Tuple[int, int]], ...]]]


# ---------------------------------------------------------------------------------
# What the harness reads from a pattern.


class PatternFacts(NamedTuple):
    """Read from the parsed tree: one sample character per class, in the order the
    classes appear; the assertion kinds present; whether any loop is lazy."""

    alphabet: Tuple[str, ...]
    assertion_kinds: FrozenSet[str]
    has_lazy_loop: bool


def pattern_facts(tree: Node) -> PatternFacts:
    samples: List[str] = []
    kinds = set()
    has_lazy_loop = False
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, Char):
            code_point = node.charset.sample()
            if code_point is not None and chr(code_point) not in samples:
                samples.append(chr(code_point))
        elif isinstance(node, Assert):
            kinds.add(node.kind)
        elif isinstance(node, Cat):
            stack.extend(reversed(node.items))
        elif isinstance(node, Alt):
            stack.extend(reversed(node.options))
        elif isinstance(node, Repeat):
            has_lazy_loop = has_lazy_loop or not node.greedy
            stack.append(node.body)
        elif isinstance(node, Group):
            stack.append(node.body)
    return PatternFacts(tuple(samples), frozenset(kinds), has_lazy_loop)


# ---------------------------------------------------------------------------------
# Known version differences in match results.

# What a version row leaves to compare on the interpreters it covers.
COMPARE_NOTHING = "nothing"
COMPARE_SPAN = "span"  # whether it matched and the overall span, not the groups


@dataclass(frozen=True)
class MatchVersionDifference:
    """One way ``re``'s match results changed between 3.9 and 3.14.

    Sisyphus follows the newer behaviour (``sisyphus``). On the versions in
    ``old_versions`` the running ``re`` is not the oracle for a case the row
    ``applies`` to, so only what ``compare`` names is compared there; the newer CI
    cells still compare everything. ``example_old`` and ``example_new`` are what
    ``re`` gives for the example, the same in all three modes. ``verified`` lists the
    interpreters the example was run on; ``unverified`` the versions in range nobody
    has run yet. ``test_match_version_table_matches_this_interpreter`` re-checks the
    example on whatever interpreter runs the suite, so a wrong row fails in CI.
    """

    construct: str
    old_versions: Tuple[Tuple[int, int], Tuple[int, int]]  # [first, after_last)
    old_re: str
    new_re: str
    sisyphus: str
    compare: str
    example_pattern: str
    example_text: str
    example_old: Outcome
    example_new: Outcome
    verified: Tuple[str, ...]
    unverified: Tuple[str, ...]
    applies: Callable[[PatternFacts, str], bool]

    def covers_running_version(self) -> bool:
        first, after_last = self.old_versions
        return first <= sys.version_info[:2] < after_last

    def expected_example(self) -> Outcome:
        if self.covers_running_version():
            return self.example_old
        return self.example_new


def _not_word_boundary_on_empty_text(facts: PatternFacts, text: str) -> bool:
    # Before 3.14 sre fails \B outright when the whole string is empty, so the row
    # covers exactly the empty input, and only for patterns that contain \B.
    return text == "" and NOT_WORD_BOUNDARY in facts.assertion_kinds


def _has_lazy_loop(facts: PatternFacts, text: str) -> bool:
    # Every capture disagreement seen on 3.10.22 (a run of 3,000 generated patterns,
    # SISYPHUS_FUZZ_SEED=7) was in a pattern with a lazy loop, with the overall span
    # right; many had a group starting after it ends. No narrower test was found. On
    # the same corpus re on 3.11.17 and 3.13.16 gave exactly what 3.12.15 gave.
    return facts.has_lazy_loop


_VERIFIED_LOCALLY = ("3.10.22", "3.11.17", "3.12.15", "3.13.16", "3.14.7")
# The CI cells of GitHub Actions run 50418923281 (19 December 2026), where both rows'
# examples behaved as stated: macOS and Windows provide 3.9.13 and 3.10.11, Linux
# 3.9.25 and 3.10.22.
_VERIFIED = _VERIFIED_LOCALLY + (
    "3.9.13", "3.9.25", "3.10.11", "3.11.9", "3.11.18", "3.12.10", "3.12.16",
    "3.13.17", "3.13.18", "3.14.10", "3.14.11",
)

MATCH_VERSION_TABLE: Tuple[MatchVersionDifference, ...] = (
    # Measured 19 December 2026 with re.search, re.match and re.fullmatch of r"\B"
    # on "": ((0, 0), ()) in all three modes on 3.14.7; None in all three on 3.10.22,
    # 3.11.17, 3.12.15 and 3.13.16. The same split held for r"a*\B", r"^\B$", r"\B\B"
    # and (?a)\B on "". On "!" and "\n" every version matches at (0, 0) in search and
    # match.
    MatchVersionDifference(
        construct="\\B on the empty string",
        old_versions=((3, 9), (3, 14)),
        old_re="\\B never matches when the string is empty",
        new_re="\\B matches at 0 in the empty string",
        sisyphus="matches, as 3.14 does",
        compare=COMPARE_NOTHING,
        example_pattern="\\B",
        example_text="",
        example_old=None,
        example_new=((0, 0), ()),
        verified=_VERIFIED,
        unverified=(),
        applies=_not_word_boundary_on_empty_text,
    ),
    # Measured 19 December 2026: (a*)+?a on "a" gives span (0, 1) in all three modes
    # everywhere, and group 1 (1, 0) on 3.10.22 but (0, 0) on 3.11.17, 3.12.15,
    # 3.13.16 and 3.14.7. (0, 0) is the hand-traced answer: the first, mandatory
    # iteration gives back its "a" so the final "a" can match, leaving group 1 empty
    # at 0. 3.11.9 in CI already gives (0, 0), so the change is in 3.11.0's range
    # of patch releases from the first one CI installs.
    MatchVersionDifference(
        construct="group spans after backtracking through a lazy loop",
        old_versions=((3, 9), (3, 11)),
        old_re="a group can keep a start from an abandoned path, even after its end",
        new_re="group spans as the successful path left them",
        sisyphus="as 3.11 does",
        compare=COMPARE_SPAN,
        example_pattern="(a*)+?a",
        example_text="a",
        example_old=((0, 1), ((1, 0),)),
        example_new=((0, 1), ((0, 0),)),
        verified=_VERIFIED,
        unverified=(),
        applies=_has_lazy_loop,
    ),
)


def version_rows_for(facts: PatternFacts, text: str) -> List[MatchVersionDifference]:
    return [
        row
        for row in MATCH_VERSION_TABLE
        if row.covers_running_version() and row.applies(facts, text)
    ]


# ---------------------------------------------------------------------------------
# Curated patterns, as (pattern, flags).

CURATED_PATTERNS: Tuple[Tuple[str, str], ...] = (
    # The empty-iteration rule in loops with an upper bound (found by the M2 review).
    ("(?:()|a){0,3}$", ""),
    ("(?:(b)|()|a){0,2}$", ""),
    # docs/10-experiments.md sections 2 to 7, every pattern the dialect supports.
    ("(a+)+$", ""),
    ("(a|a)*$", ""),
    ("(a|aa)+$", ""),
    ("(a*)*$", ""),
    ("^(\\w+\\s?)*$", ""),
    ("(?:x+x+)+y", ""),
    ("^(a+)+$", ""),
    ("(?:a+)+$", ""),
    ("(.*a){8}$", ""),
    ("a*a*a*a*$", ""),
    ("\\s+$", ""),
    (".*.*=.*", ""),
    ("(a+)+", ""),
    ("(a*)*", ""),
    ("(a|)*", ""),
    ("(a*?)*", ""),
    ("(a*)+", ""),
    ("(a?)*?b", ""),
    ("()*", ""),
    ("(a*)*?", ""),
    ("(xa*)*$", ""),
    ("(x(a*)*)*$", ""),
    ("(x(a?)*)*$", ""),
    ("(x(a*)*?)*$", ""),
    ("(x(|))*$", ""),
    ("(x(a|)*)*$", ""),
    ("(x(a*)+)*$", ""),
    ("(a+)+b|a*c", ""),
    ("(a|b|ab)*$", ""),
    ("(\\d+)*\\.", ""),
    # docs/03-regex-dialect.md section 7.
    ("a|ab", ""),
    ("a*a", ""),
    ("a*?a", ""),
    ("a$", ""),
    ("a\\Z", ""),
    ("a.b", ""),
    ("a^b", ""),
    ("b+", ""),
    ("", ""),
    # Nested loops whose bodies can match empty.
    ("((a*)*)*", ""),
    ("(()*)*", ""),
    ("(a*)*b", ""),
    ("(()|a)*", ""),
    ("(a|())*", ""),
    ("(a?)+", ""),
    ("(a*)+?", ""),
    ("((a)*)*", ""),
    ("(?:(a*)b?)*", ""),
    ("(?:a?)+?b", ""),
    ("(a?){2,3}", ""),
    ("(a*){3}", ""),
    ("(a*){2,}", ""),
    ("(a*){0,2}?b", ""),
    # Captures inside loops.
    ("(a)*", ""),
    ("(a)+b", ""),
    ("(a|b)*", ""),
    ("((a)|b)+", ""),
    ("(?:(a)|b)*", ""),
    ("(?:(a)|(b))*", ""),
    ("(a(b)?)+", ""),
    ("(?:a|(b))*a", ""),
    ("(a)(b)?", ""),
    ("(a)|(b)", ""),
    ("(?P<first>a)(?P<second>b*)", ""),
    # Alternation inside loops.
    ("(?:a|ab)*b", ""),
    ("(?:ab|a)*$", ""),
    ("(?:a|b|)*?b", ""),
    ("(a|ab)(c|bcd)?", ""),
    ("(?:a|b)*?(a)", ""),
    # Counted loops.
    ("a{2}", ""),
    ("a{2,3}", ""),
    ("a{2,}", ""),
    ("a{0}", ""),
    ("(a){0}", ""),
    ("a{2,3}?", ""),
    ("a{0,2}?a", ""),
    ("(ab){1,2}", ""),
    ("(a|b){0,2}a", ""),
    ("x{1,3}?y", ""),
    ("(?:a{2}){2}", ""),
    ("a{3,5}$", ""),
    ("(a{2,}?)+$", ""),
    ("(a|b){2}?$", ""),
    # Lazy quantifiers at the end of a pattern.
    ("a+?", ""),
    ("a??", ""),
    ("a*?$", ""),
    # Anchors.
    ("^a", ""),
    ("\\Aa", ""),
    ("^$", ""),
    ("$", ""),
    ("\\A\\Z", ""),
    ("$\\n", ""),
    ("(?:^|a)b", ""),
    ("a(?:$|b)", ""),
    ("\\bab\\b", ""),
    ("\\Ba\\B", ""),
    ("\\b", ""),
    ("\\B", ""),
    ("a\\b", ""),
    ("\\B!", ""),
    ("^\\B$", ""),
    ("^a$", "m"),
    ("a$", "m"),
    ("^", "m"),
    ("$", "m"),
    ("^$", "m"),
    ("\\A^", "m"),
    ("$\\Z", "m"),
    ("(?m)^a*$", ""),
    # Classes.
    ("[ab]+", ""),
    ("[^a]*", ""),
    ("[a-c]*b", ""),
    ("\\d+\\w*", ""),
    ("\\W\\s", ""),
    ("\\D\\S", ""),
    ("[\\w!]+", ""),
    ("[^\\n]*$", ""),
    (".+", ""),
    # Flags.
    (".", "s"),
    (".+$", "s"),
    ("a.$", "ms"),
    ("(?s).*", ""),
    ("\\w+", "a"),
    ("\\b\\w", "a"),
    ("\\w\\b", "a"),
    ("\\B\\W", "a"),
    ("(?a)[\\w]\\B", ""),
    ("a b # comment\n  c", "x"),
    ("(?x) a | b \\  ", ""),
    ("[ ]a", "x"),
)


# ---------------------------------------------------------------------------------
# Inputs.


def all_strings(alphabet: Tuple[str, ...], longest: int) -> List[str]:
    texts = []
    for length in range(longest + 1):
        texts.extend(
            "".join(chars) for chars in itertools.product(alphabet, repeat=length)
        )
    return texts


def inputs_for(pattern: str, flags: str, alphabet: Tuple[str, ...]) -> List[str]:
    """Deterministic inputs for one pattern, without duplicates."""
    core = alphabet[:CORE_SIZE]
    full = alphabet + tuple(c for c in BOUNDARY_CHARACTERS if c not in alphabet)
    texts = all_strings(core, CORE_LENGTH) + all_strings(full, FULL_LENGTH)
    for char in core:
        texts.append(char * LONGER_LENGTH)
        texts.append(char * (LONGER_LENGTH - 1) + "!")
    # Seeding with a string is deterministic across processes, unlike hash().
    rng = random.Random("%d %r %r" % (support.FUZZ_SEED, pattern, flags))
    for _ in range(LONGER_COUNT):
        length = rng.randint(CORE_LENGTH + 1, LONGER_LENGTH)
        texts.append("".join(rng.choice(full) for _ in range(length)))
    return list(dict.fromkeys(texts))


# ---------------------------------------------------------------------------------
# One case on each side.


def compile_with_re(pattern: str, flags: str) -> "re.Pattern":
    # FutureWarning about possible set syntax in a class is noise here.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return re.compile(pattern, support.re_flag_bits(flags))


def re_result(compiled: "re.Pattern", text: str, mode: str) -> Outcome:
    found = getattr(compiled, mode)(text)
    if found is None:
        return None
    groups = []
    for index in range(1, compiled.groups + 1):
        span = found.span(index)
        groups.append(None if span == (-1, -1) else span)
    return found.span(), tuple(groups)


def sisyphus_result(program: Program, text: str, mode: str) -> Outcome:
    """The matcher's answer in the same shape as ``re_result``. Raises
    ``BudgetExceeded`` past ``GUARD_BUDGET`` steps."""
    found = run(program, text, mode=mode, budget=GUARD_BUDGET).match
    if found is None:
        return None
    groups = tuple(None if span is None else tuple(span) for span in found.groups)
    return tuple(found.span), groups


def only_span(outcome: Outcome) -> Optional[Tuple[int, int]]:
    return None if outcome is None else outcome[0]


class Disagreement(NamedTuple):
    pattern: str
    flags: str
    text: str
    mode: str
    expected: str
    actual: str

    def describe(self) -> str:
        return "pattern=%a flags=%a text=%a mode=%s  re=%s sisyphus=%s" % self


class Tally:
    """Counts for one family of patterns, and its disagreements in order found."""

    def __init__(self) -> None:
        self.patterns = 0
        self.cases = 0
        self.compared = 0
        self.skipped = 0
        self.excluded_by_version = 0
        self.groups_tolerated_by_version = 0
        self.skipped_patterns: Dict[Tuple[str, str], int] = {}
        self.disagreements: List[Disagreement] = []

    def skip(self, pattern: str, flags: str, count: int) -> None:
        self.skipped += count
        key = (pattern, flags)
        self.skipped_patterns[key] = self.skipped_patterns.get(key, 0) + count

    def problems(self) -> Optional[str]:
        """A report if anything is wrong, else None."""
        too_many_skipped = self.skipped > MAX_SKIPPED_SHARE * self.cases
        if not self.disagreements and not too_many_skipped:
            return None
        lines = [
            "%d disagreements; %d patterns, %d cases: %d compared, %d skipped by the "
            "%d-step guard (at most %.0f%% allowed), %d excluded by a version row; "
            "%d group differences tolerated by a version row"
            % (
                len(self.disagreements), self.patterns, self.cases, self.compared,
                self.skipped, GUARD_BUDGET, MAX_SKIPPED_SHARE * 100,
                self.excluded_by_version, self.groups_tolerated_by_version,
            )
        ]
        for found in self.disagreements[:REPORTED_FAILURES]:
            lines.append("  " + found.describe())
        if self.skipped_patterns:
            lines.append("skipped cases by pattern:")
            skipped = list(self.skipped_patterns.items())[:REPORTED_FAILURES]
            for (pattern, flags), count in skipped:
                lines.append(
                    "  pattern=%a flags=%a skipped=%d" % (pattern, flags, count)
                )
        return "\n".join(lines)


def check_pattern(tally: Tally, pattern: str, flags: str) -> None:
    tally.patterns += 1
    try:
        parsed = parse(pattern, flags)
        program = build_program(parsed)
    except Exception as err:  # A pattern in the dialect must compile; report, go on.
        tally.disagreements.append(Disagreement(
            pattern, flags, "", "build", "a program",
            "%s: %s" % (type(err).__name__, err)))
        return
    compiled = compile_with_re(pattern, flags)
    facts = pattern_facts(parsed.tree)
    cases = [
        (text, mode)
        for text in inputs_for(pattern, flags, facts.alphabet)
        for mode in MODES
    ]
    tally.cases += len(cases)
    guard_hits = 0
    for number, (text, mode) in enumerate(cases):
        if guard_hits >= GUARD_HITS_PER_PATTERN:
            tally.skip(pattern, flags, len(cases) - number)
            return
        compare = [row.compare for row in version_rows_for(facts, text)]
        if COMPARE_NOTHING in compare:
            tally.excluded_by_version += 1
            continue
        try:
            ours = sisyphus_result(program, text, mode)
        except BudgetExceeded:
            guard_hits += 1
            tally.skip(pattern, flags, 1)
            continue
        except Exception as err:  # Any other exception is a failure to report.
            tally.disagreements.append(Disagreement(
                pattern, flags, text, mode, "no exception",
                "%s: %s" % (type(err).__name__, err)))
            continue
        theirs = re_result(compiled, text, mode)
        tally.compared += 1
        if ours == theirs:
            continue
        if COMPARE_SPAN in compare and only_span(ours) == only_span(theirs):
            tally.groups_tolerated_by_version += 1
            continue
        tally.disagreements.append(
            Disagreement(pattern, flags, text, mode, repr(theirs), repr(ours))
        )


def generated_patterns() -> List[Tuple[str, str]]:
    count = support.fuzz_count(DEFAULT_GENERATED)
    patterns = []
    for generated in support.generate_patterns(support.FUZZ_SEED + 7, count):
        pattern, flags = support.print_generated(generated)
        if len(pattern) <= MAX_PATTERN_LENGTH:
            patterns.append((pattern, flags))
    return patterns


# ---------------------------------------------------------------------------------
# Tests.


class MatchVersionTableTests(unittest.TestCase):
    def test_match_version_table_matches_this_interpreter(self):
        # Each row's example must behave on this interpreter as the row says. A
        # failure here means the table is wrong for this version, not the matcher.
        for row in MATCH_VERSION_TABLE:
            compiled = compile_with_re(row.example_pattern, "")
            for mode in MODES:
                with self.subTest(row.construct, mode=mode):
                    self.assertEqual(
                        re_result(compiled, row.example_text, mode),
                        row.expected_example(),
                    )

    def test_each_row_applies_to_its_own_example(self):
        for row in MATCH_VERSION_TABLE:
            with self.subTest(row.construct):
                facts = pattern_facts(parse(row.example_pattern, "").tree)
                self.assertTrue(row.applies(facts, row.example_text))

    def test_matcher_gives_the_newer_result_for_each_row_on_every_version(self):
        # Sisyphus follows the newer re. On interpreters a row covers, the
        # differential test cannot check this case, so it is checked here against the
        # newer result, measured on the interpreters listed in the row.
        for row in MATCH_VERSION_TABLE:
            program = build_program(parse(row.example_pattern, ""))
            for mode in MODES:
                with self.subTest(row.construct, mode=mode):
                    self.assertEqual(
                        sisyphus_result(program, row.example_text, mode),
                        row.example_new,
                    )

    def test_not_word_boundary_row_covers_only_the_empty_string(self):
        row = MATCH_VERSION_TABLE[0]
        with_b = PatternFacts(("!",), frozenset((NOT_WORD_BOUNDARY,)), False)
        without_b = PatternFacts(("!",), frozenset(), False)
        self.assertFalse(row.applies(with_b, "!"))
        self.assertFalse(row.applies(without_b, ""))


class MatcherAgreesWithReTests(unittest.TestCase):
    """F4 on each family of patterns. One failure lists every kind of problem."""

    def run_family(self, patterns: List[Tuple[str, str]]) -> None:
        tally = Tally()
        for pattern, flags in patterns:
            check_pattern(tally, pattern, flags)
        report = tally.problems()
        if report is not None:
            self.fail(report)

    def test_curated_patterns_agree_with_re_in_all_three_modes(self):
        self.run_family(list(CURATED_PATTERNS))

    def test_generated_patterns_agree_with_re_in_all_three_modes(self):
        self.run_family(generated_patterns())


class TrickyAgreementTests(unittest.TestCase):
    """A few named cases where a plausible matcher goes wrong. Each expected value was
    measured with ``re`` on CPython 3.10.22, 3.11.17, 3.12.15, 3.13.16 and 3.14.7,
    which agreed, and is re-checked against the running ``re`` before the matcher is
    asked."""

    def assert_agrees(
        self, pattern: str, text: str, mode: str, expected: Outcome
    ) -> None:
        self.assertEqual(re_result(compile_with_re(pattern, ""), text, mode), expected)
        program = build_program(parse(pattern, ""))
        self.assertEqual(sisyphus_result(program, text, mode), expected)

    def test_star_of_star_records_its_final_empty_iteration_in_the_group(self):
        # (a*)*  on "aab": the first iteration takes "aa", a second, empty one at 2 is
        # allowed and sets group 1 to (2, 2); a third at 2 would be refused.
        self.assert_agrees("(a*)*", "aab", "match", ((0, 2), ((2, 2),)))

    def test_star_of_star_before_dollar_matches_empty_at_the_end(self):
        # (a*)*$ on "aab": no path from 0, 1 or 2 reaches "$", because "b" is never
        # consumed. At 3 one empty iteration runs before "$", so group 1 is (3, 3).
        self.assert_agrees("(a*)*$", "aab", "search", ((3, 3), ((3, 3),)))

    def test_capture_in_an_alternative_survives_a_later_iteration_without_it(self):
        # (?:(a)|b)* on "ab": the second iteration takes "b" and does not reset group
        # 1, so it keeps the "a" from the first iteration.
        self.assert_agrees("(?:(a)|b)*", "ab", "match", ((0, 2), ((0, 1),)))

    def test_optional_group_inside_a_loop_keeps_its_earlier_capture(self):
        # (a(b)?)+ on "aba": the second iteration matches "a" without "b"; group 2
        # still holds the "b" of the first iteration.
        self.assert_agrees("(a(b)?)+", "aba", "match", ((0, 3), ((2, 3), (1, 2))))

    def test_lazy_star_of_star_leaves_its_group_unset(self):
        # (a*)*? on "aa": the lazy loop takes zero iterations and the empty match
        # succeeds, so group 1 never took part (docs/10-experiments.md section 5.1).
        self.assert_agrees("(a*)*?", "aa", "match", ((0, 0), (None,)))


if __name__ == "__main__":
    unittest.main()
