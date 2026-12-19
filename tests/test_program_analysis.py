"""The analysis program: ``build_program(parsed, analysis=True)`` writes counted loops
out as copies of their body, widens the ones over the copy budget, and stops with
``AnalysisBudgetExceeded`` where widening could lose real paths
(docs/05-architecture.md section 4.3 "The analysis program", section 6.3).

What this module proves:

- A pattern whose loops are all natural (``*``, ``+``, ``?``, ``{0}``, ``{1}``,
  ``{0,1}``, ``{1,}``, nested or not), or that has no loops, gets an analysis program
  equal to its exact program, with nothing widened.
- A counted loop within budget is written out exactly as the layout block in section
  4.3 prescribes: ``LOOP_INIT``, one ``ITER_MANDATORY`` plus body per mandatory copy,
  one ``SPLIT`` / ``ITER_OPTIONAL`` / body per optional copy with every ``SPLIT``
  leaving to the one exit, or a single ``SPLIT`` / ``ITER_OPTIONAL`` / body / ``JMP``
  loop when there is no maximum. Lazy loops reverse the ``SPLIT``. Copies keep the ids
  of the loops inside them and give each its own ``LOOP_INIT``.
- The copy budget is applied as written: loops in ``LOOP_INIT`` order, each costing its
  written-out copies times the copies of every written-out counted loop around it,
  written out only while the running total stays at most ``MAX_COUNTED_COPIES``.
- A loop over budget whose body cannot match the empty string is widened to the
  natural loop with minimum ``min(m, 1)``, no maximum and the same greediness, and its
  id is listed in ``Program.widened``. One whose body can (assertions counted as able
  to) raises ``AnalysisBudgetExceeded`` for counted repeat copies.
- An analysis program longer than ``MAX_PROGRAM_SIZE`` raises ``AnalysisBudgetExceeded``
  for program size, while the exact program of the same pattern compiles.
- ``ITER_MANDATORY`` and ``ITER_OPTIONAL`` never appear in an exact program.
- On generated trees, every analysis program keeps the structural invariants the spec
  implies (see ``GeneratedPatternTests``).

Where expected values come from: every listing is worked out by hand from the layout
block in docs/05-architecture.md section 4.3 and, for nodes that are not counted loops,
from the exact compile table in the same section (the same rules tests/test_program.py
states). The address of each instruction is in a comment. Listings too long to write
out are built in the test from the same layout rule, with the arithmetic in a comment.
No expected value comes from running ``sisyphus.program``.
"""

from __future__ import annotations

import inspect
import sys
import unittest
from typing import Dict, List, Optional

from sisyphus import limits
from sisyphus import program as program_module
from sisyphus.charset import CharSet, word_class
from sisyphus.errors import (
    AnalysisBudgetExceeded,
    PatternError,
    SisyphusError,
    TooLarge,
)
from sisyphus.parser import parse
from sisyphus.program import Program, build_program
from sisyphus.syntax import (
    WORD_BOUNDARY,
    Alt,
    Assert,
    Cat,
    Char,
    Empty,
    Group,
    Node,
    ParsedPattern,
    Repeat,
)
from tests import support

MATCH = ("MATCH",)

COPIES_LIMIT = limits.LIMIT_NAMES["MAX_COUNTED_COPIES"]
SIZE_LIMIT = limits.LIMIT_NAMES["MAX_PROGRAM_SIZE"]

ITER_OPCODES = frozenset(("ITER_MANDATORY", "ITER_OPTIONAL"))


def char(chars: str) -> tuple:
    return ("CHAR", CharSet.of(chars))


def split(first: int, second: int) -> tuple:
    return ("SPLIT", first, second)


def jmp(target: int) -> tuple:
    return ("JMP", target)


def save(slot: int) -> tuple:
    return ("SAVE", slot)


def assertion(kind: str) -> tuple:
    return ("ASSERT", kind)


def loop_init(loop: int) -> tuple:
    return ("LOOP_INIT", loop)


def loop_check(loop, low, high, greedy, body, exit_) -> tuple:
    return ("LOOP_CHECK", loop, low, high, greedy, body, exit_)


def loop_iter(loop: int) -> tuple:
    return ("LOOP_ITER", loop)


def mandatory(loop: int) -> tuple:
    return ("ITER_MANDATORY", loop)


def optional(loop: int) -> tuple:
    return ("ITER_OPTIONAL", loop)


def exact(pattern: str, flags: str = "") -> Program:
    return build_program(parse(pattern, flags))


def analysis(pattern: str, flags: str = "") -> Program:
    return build_program(parse(pattern, flags), analysis=True)


def one_char_natural_loop(low, greedy: bool, letter: str = "a") -> list:
    """The exact listing of a natural loop over one character with no maximum, which
    is also what a widened counted loop over one character must be:

    0 LOOP_INIT 0
    1 LOOP_CHECK 0, low, None, greedy, body=2, exit=5
    2 LOOP_ITER 0
    3 CHAR letter
    4 JMP 1
    5 MATCH
    """
    return [
        loop_init(0),
        loop_check(0, low, None, greedy, 2, 5),
        loop_iter(0),
        char(letter),
        jmp(1),
        MATCH,
    ]


def frames_in_use() -> int:
    """How many Python frames are on the stack, this function's own included."""
    count = 0
    frame = inspect.currentframe()
    while frame is not None:
        count += 1
        frame = frame.f_back
    return count


class AnalysisTestCase(unittest.TestCase):
    def assert_listing(self, pattern: str, expected, flags: str = "") -> Program:
        program = analysis(pattern, flags)
        self.assertEqual(program.instructions, tuple(expected))
        return program

    def assert_widened(self, program: Program, expected) -> None:
        # The spec says only that widened "lists the loop ids"; order is compared
        # sorted so that a list in another order is not a failure.
        self.assertEqual(sorted(program.widened), sorted(expected))
        self.assertEqual(len(program.widened), len(expected))

    def assert_budget_exceeded(self, pattern: str, limit: str) -> AnalysisBudgetExceeded:
        parsed = parse(pattern)
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_program(parsed, analysis=True)
        err = caught.exception
        self.assertEqual(err.limit, limit)
        return err


# ---------------------------------------------------------------------------------
# Patterns without counted loops.


NATURAL_ONLY = (
    # (pattern, flags). No loops at all:
    ("", ""),
    ("a", ""),
    ("abc", ""),
    ("a|b|c", ""),
    ("a|", ""),
    ("(a)(?:b)(?P<n>c)", ""),
    ("((a)b)(c)", ""),
    ("^a$", ""),
    ("\\A\\b\\B\\Z", ""),
    ("\\b", "a"),
    ("^a$", "m"),
    ("a.b", "s"),
    ("a b # comment", "x"),
    # Every natural loop form, greedy and lazy:
    ("a*", ""),
    ("a+", ""),
    ("a?", ""),
    ("a{0}", ""),
    ("a{0,0}", ""),
    ("a{1}", ""),
    ("a{1,1}", ""),
    ("a{0,1}", ""),
    ("a{,1}", ""),
    ("a{1,}", ""),
    ("a*?", ""),
    ("a+?", ""),
    ("a??", ""),
    ("a{0}?", ""),
    ("a{1}?", ""),
    ("a{0,1}?", ""),
    ("a{1,}?", ""),
    # Nesting and mixtures:
    ("(?:a*)*", ""),
    ("(a+)+", ""),
    ("((a*)*)*", ""),
    ("(x(a*)+)*$", ""),
    ("(?:a|b)*c", ""),
    ("(?:a?b+)*?c{1}", ""),
    ("(?:(?:a{0,1}){1,}){0}", ""),
    ("\\b(?:\\w+\\s?)+$", "a"),
    ("(?:x|y(?:x|ya)*b)*b", ""),
)


class NaturalLoopsUnchangedTests(AnalysisTestCase):
    """Section 4.3: "for a pattern without them the two are equal"."""

    def test_analysis_program_equals_exact_program_field_by_field(self):
        for pattern, flags in NATURAL_ONLY:
            with self.subTest(pattern=pattern, flags=flags):
                parsed = parse(pattern, flags)
                exact_program = build_program(parsed)
                analysis_program = build_program(parsed, analysis=True)
                self.assertEqual(analysis_program.instructions, exact_program.instructions)
                self.assertEqual(analysis_program.group_count, exact_program.group_count)
                self.assertEqual(analysis_program.loop_count, exact_program.loop_count)
                self.assertEqual(analysis_program.word, exact_program.word)
                self.assertEqual(tuple(analysis_program.widened), ())

    def test_analysis_program_equals_exact_program_as_a_whole(self):
        for pattern, flags in NATURAL_ONLY:
            with self.subTest(pattern=pattern, flags=flags):
                parsed = parse(pattern, flags)
                self.assertEqual(
                    build_program(parsed, analysis=True), build_program(parsed)
                )

    def test_analysis_false_is_the_exact_program(self):
        for pattern in ("a*", "a{2,3}", "(?:a|){100}", "a{65}"):
            with self.subTest(pattern=pattern):
                parsed = parse(pattern)
                self.assertEqual(
                    build_program(parsed, analysis=False), build_program(parsed)
                )

    def test_natural_loops_compile_without_iter_opcodes(self):
        for pattern, flags in NATURAL_ONLY:
            with self.subTest(pattern=pattern, flags=flags):
                opcodes = {ins[0] for ins in analysis(pattern, flags).instructions}
                self.assertFalse(opcodes & ITER_OPCODES)


# ---------------------------------------------------------------------------------
# Hand listings of written-out counted loops.


class WrittenOutListingTests(AnalysisTestCase):
    def test_exact_count_two_is_two_mandatory_copies(self):
        program = self.assert_listing(
            "a{2}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1: copy 1
                char("a"),  # 2
                mandatory(0),  # 3: copy 2
                char("a"),  # 4
                MATCH,  # 5
            ],
        )
        self.assertEqual(tuple(program.widened), ())
        self.assertEqual(program.loop_count, 1)
        self.assertEqual(program.group_count, 0)

    def test_range_two_to_three_is_two_mandatory_then_one_optional(self):
        self.assert_listing(
            "a{2,3}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                char("a"),  # 2
                mandatory(0),  # 3
                char("a"),  # 4
                split(6, 8),  # 5: copy 3 is optional; body_3 = 6, exit = 8
                optional(0),  # 6
                char("a"),  # 7
                MATCH,  # 8: exit
            ],
        )

    def test_lazy_range_reverses_the_split(self):
        self.assert_listing(
            "a{2,3}?",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                char("a"),  # 2
                mandatory(0),  # 3
                char("a"),  # 4
                split(8, 6),  # 5: lazy, SPLIT exit, body_3
                optional(0),  # 6
                char("a"),  # 7
                MATCH,  # 8
            ],
        )

    def test_range_from_zero_has_only_optional_copies_all_leaving_to_one_exit(self):
        self.assert_listing(
            "a{0,2}",
            [
                loop_init(0),  # 0
                split(2, 7),  # 1: copy 1, body_1 = 2, exit = 7
                optional(0),  # 2
                char("a"),  # 3
                split(5, 7),  # 4: copy 2, body_2 = 5, the same exit
                optional(0),  # 5
                char("a"),  # 6
                MATCH,  # 7: exit
            ],
        )

    def test_lazy_range_from_zero_reverses_every_split(self):
        self.assert_listing(
            "a{0,2}?",
            [
                loop_init(0),  # 0
                split(7, 2),  # 1
                optional(0),  # 2
                char("a"),  # 3
                split(7, 5),  # 4
                optional(0),  # 5
                char("a"),  # 6
                MATCH,  # 7
            ],
        )

    def test_unbounded_count_is_mandatory_copies_then_one_optional_loop(self):
        self.assert_listing(
            "a{2,}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                char("a"),  # 2
                mandatory(0),  # 3
                char("a"),  # 4
                split(6, 9),  # 5: head, SPLIT body, exit
                optional(0),  # 6: body
                char("a"),  # 7
                jmp(5),  # 8: back to head
                MATCH,  # 9: exit
            ],
        )

    def test_lazy_unbounded_count_after_a_prefix_reverses_the_head_split(self):
        self.assert_listing(
            "xa{2,}?y",
            [
                char("x"),  # 0
                loop_init(0),  # 1
                mandatory(0),  # 2
                char("a"),  # 3
                mandatory(0),  # 4
                char("a"),  # 5
                split(10, 7),  # 6: head, lazy: SPLIT exit, body
                optional(0),  # 7: body
                char("a"),  # 8
                jmp(6),  # 9
                char("y"),  # 10: exit
                MATCH,  # 11
            ],
        )

    def test_multi_character_body_is_copied_whole(self):
        self.assert_listing(
            "(?:ab){2}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                char("a"),  # 2
                char("b"),  # 3
                mandatory(0),  # 4
                char("a"),  # 5
                char("b"),  # 6
                MATCH,  # 7
            ],
        )

    def test_capturing_group_saves_are_duplicated_in_every_copy(self):
        program = self.assert_listing(
            "(a){2}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                save(0),  # 2: group 1 start, slot 0 in both copies
                char("a"),  # 3
                save(1),  # 4
                mandatory(0),  # 5
                save(0),  # 6
                char("a"),  # 7
                save(1),  # 8
                MATCH,  # 9
            ],
        )
        self.assertEqual(program.group_count, 1)

    def test_inner_loop_keeps_its_id_and_gets_its_own_init_in_each_copy(self):
        # Outer {2} is loop 0 (its LOOP_INIT comes first), inner * is loop 1. The inner
        # loop is natural, so each copy holds its exact form at its own addresses.
        program = self.assert_listing(
            "(?:a*){2}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1: copy 1
                loop_init(1),  # 2
                loop_check(1, 0, None, True, 4, 7),  # 3
                loop_iter(1),  # 4
                char("a"),  # 5
                jmp(3),  # 6
                mandatory(0),  # 7: copy 2, also the exit of copy 1's inner loop
                loop_init(1),  # 8
                loop_check(1, 0, None, True, 10, 13),  # 9
                loop_iter(1),  # 10
                char("a"),  # 11
                jmp(9),  # 12
                MATCH,  # 13
            ],
        )
        self.assertEqual(program.loop_count, 2)
        self.assertEqual(tuple(program.widened), ())

    def test_natural_loop_inside_mandatory_and_optional_copies(self):
        # (?:a?){1,2}: counted (finite maximum 2). One mandatory copy, one optional.
        self.assert_listing(
            "(?:a?){1,2}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                loop_init(1),  # 2
                loop_check(1, 0, 1, True, 4, 7),  # 3
                loop_iter(1),  # 4
                char("a"),  # 5
                jmp(3),  # 6
                split(8, 14),  # 7: optional copy 2, exit = 14
                optional(0),  # 8
                loop_init(1),  # 9
                loop_check(1, 0, 1, True, 11, 14),  # 10: inner exit is the loop exit
                loop_iter(1),  # 11
                char("a"),  # 12
                jmp(10),  # 13
                MATCH,  # 14
            ],
        )

    def test_nested_counted_loops_are_both_written_out(self):
        # (?:a{2}){3}: outer costs 3 (total 3), inner 2 * 3 = 6 (total 9) <= 64.
        # Each outer copy is ITER_MANDATORY 0, LOOP_INIT 1, then two inner copies of
        # (ITER_MANDATORY 1, CHAR a): 6 instructions, starting at 1, 7, 13.
        expected = [loop_init(0)]
        for _ in range(3):
            expected += [mandatory(0), loop_init(1)]
            expected += [mandatory(1), char("a")] * 2
        expected.append(MATCH)
        self.assertEqual(len(expected), 20)
        program = self.assert_listing("(?:a{2}){3}", expected)
        self.assertEqual(tuple(program.widened), ())
        self.assertEqual(program.loop_count, 2)

    def test_counted_loop_after_other_content_has_absolute_addresses(self):
        # Each copy of (?:ab|cd) is SPLIT here+1, next; CHAR a; CHAR b; JMP end; CHAR c;
        # CHAR d, so the SPLIT and JMP targets differ copy by copy. (?:a|b) would not do:
        # CPython's parse dump makes it one IN [a, b], with no BRANCH to compile.
        self.assert_listing(
            "x(?:ab|cd){2,3}y",
            [
                char("x"),  # 0
                loop_init(0),  # 1
                mandatory(0),  # 2: copy 1
                split(4, 7),  # 3
                char("a"),  # 4
                char("b"),  # 5
                jmp(9),  # 6: end of copy 1's alternation
                char("c"),  # 7
                char("d"),  # 8
                mandatory(0),  # 9: copy 2
                split(11, 14),  # 10
                char("a"),  # 11
                char("b"),  # 12
                jmp(16),  # 13
                char("c"),  # 14
                char("d"),  # 15
                split(17, 24),  # 16: optional copy 3, exit = 24
                optional(0),  # 17
                split(19, 22),  # 18
                char("a"),  # 19
                char("b"),  # 20
                jmp(24),  # 21: end of copy 3's alternation is the loop exit
                char("c"),  # 22
                char("d"),  # 23
                char("y"),  # 24: exit
                MATCH,  # 25
            ],
        )

    def test_loops_after_a_counted_loop_keep_their_exact_ids(self):
        # Exact numbering: a{2} is 0, b* is 1. Copies do not renumber anything.
        program = self.assert_listing(
            "a{2}b*",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                char("a"),  # 2
                mandatory(0),  # 3
                char("a"),  # 4
                loop_init(1),  # 5
                loop_check(1, 0, None, True, 7, 10),  # 6
                loop_iter(1),  # 7
                char("b"),  # 8
                jmp(6),  # 9
                MATCH,  # 10
            ],
        )
        self.assertEqual(program.loop_count, 2)

    def test_written_out_program_keeps_group_count_and_word_set(self):
        program = analysis("(\\ba){2}(b)", flags="a")
        self.assertEqual(program.group_count, 2)
        self.assertEqual(program.word, word_class(True))
        self.assertEqual(analysis("(\\ba){2}").word, word_class(False))

    def test_building_twice_gives_equal_programs(self):
        parsed = parse("x(?:a|b){2,3}(?:c*){2,}d{100}")
        self.assertEqual(
            build_program(parsed, analysis=True), build_program(parsed, analysis=True)
        )


# ---------------------------------------------------------------------------------
# The copy budget.


class CopyBudgetTests(AnalysisTestCase):
    def test_limit_values_are_the_ones_this_arithmetic_assumes(self):
        self.assertEqual(limits.MAX_COUNTED_COPIES, 64)
        self.assertEqual(limits.MAX_PROGRAM_SIZE, 20_000)

    def test_sixty_four_copies_are_written_out(self):
        # a{64} costs 64, which stays at most 64.
        expected = [loop_init(0)] + [mandatory(0), char("a")] * 64 + [MATCH]
        self.assertEqual(len(expected), 130)
        program = self.assert_listing("a{64}", expected)
        self.assertEqual(tuple(program.widened), ())

    def test_sixty_five_copies_are_widened_to_plus(self):
        # a{65} costs 65 > 64; body a cannot match empty; min(65, 1) = 1.
        program = self.assert_listing("a{65}", one_char_natural_loop(1, True))
        self.assertEqual(tuple(program.widened), (0,))

    def test_sixty_four_optional_copies_are_written_out(self):
        # a{0,64} costs its maximum, 64. Copy k (k = 0..63) starts at 1 + 3k with
        # SPLIT body, exit; ITER_OPTIONAL; CHAR a. exit = 1 + 3 * 64 = 193.
        expected = [loop_init(0)]
        for k in range(64):
            base = 1 + 3 * k
            expected += [split(base + 1, 193), optional(0), char("a")]
        expected.append(MATCH)
        self.assertEqual(len(expected), 194)
        program = self.assert_listing("a{0,64}", expected)
        self.assertEqual(tuple(program.widened), ())

    def test_sixty_five_optional_copies_are_widened_to_star(self):
        program = self.assert_listing("a{0,65}", one_char_natural_loop(0, True))
        self.assertEqual(tuple(program.widened), (0,))

    def test_unbounded_count_costs_its_minimum_plus_one(self):
        # a{63,} costs 63 + 1 = 64: written out. 63 mandatory copies fill 1..126, the
        # head SPLIT is at 127, body at 128, back JMP at 130, exit at 131.
        expected = [loop_init(0)] + [mandatory(0), char("a")] * 63
        expected += [split(128, 131), optional(0), char("a"), jmp(127), MATCH]
        self.assertEqual(len(expected), 132)
        program = self.assert_listing("a{63,}", expected)
        self.assertEqual(tuple(program.widened), ())

    def test_unbounded_count_over_budget_is_widened(self):
        # a{64,} costs 64 + 1 = 65 > 64.
        program = self.assert_listing("a{64,}", one_char_natural_loop(1, True))
        self.assertEqual(tuple(program.widened), (0,))

    def test_two_sequential_loops_filling_the_budget_exactly_are_both_written(self):
        # a{32} costs 32 (total 32), b{32} costs 32 (total 64 <= 64).
        expected = [loop_init(0)] + [mandatory(0), char("a")] * 32
        expected += [loop_init(1)] + [mandatory(1), char("b")] * 32
        expected.append(MATCH)
        self.assertEqual(len(expected), 131)
        program = self.assert_listing("a{32}b{32}", expected)
        self.assertEqual(tuple(program.widened), ())

    def test_second_loop_that_would_overflow_the_total_is_widened(self):
        # a{32} costs 32 (total 32); b{33} would make 65 > 64, so it is widened to
        # b+. a{32} fills 0..64; b+ starts at 65.
        expected = [loop_init(0)] + [mandatory(0), char("a")] * 32
        expected += [
            loop_init(1),  # 65
            loop_check(1, 1, None, True, 67, 70),  # 66
            loop_iter(1),  # 67
            char("b"),  # 68
            jmp(66),  # 69
            MATCH,  # 70
        ]
        program = self.assert_listing("a{32}b{33}", expected)
        self.assertEqual(tuple(program.widened), (1,))

    def test_inner_loop_cost_is_multiplied_by_the_outer_copies(self):
        # Outer {8} is loop 0, taken first: costs 8, total 8. Inner {8} is loop 1:
        # 8 copies times the 8 copies of the written-out loop around it = 64, total
        # 72 > 64, so the inner loop is widened to (?:a)+. Each outer copy k
        # (k = 0..7) starts at base = 1 + 6k:
        #   base   ITER_MANDATORY 0
        #   base+1 LOOP_INIT 1
        #   base+2 LOOP_CHECK 1, 1, None, True, base+3, base+6
        #   base+3 LOOP_ITER 1
        #   base+4 CHAR a
        #   base+5 JMP base+2
        # and MATCH is at 1 + 48 = 49.
        expected = [loop_init(0)]
        for k in range(8):
            base = 1 + 6 * k
            expected += [
                mandatory(0),
                loop_init(1),
                loop_check(1, 1, None, True, base + 3, base + 6),
                loop_iter(1),
                char("a"),
                jmp(base + 2),
            ]
        expected.append(MATCH)
        self.assertEqual(len(expected), 50)
        program = self.assert_listing("(?:(?:a){8}){8}", expected)
        self.assertEqual(tuple(program.widened), (1,))
        self.assertEqual(program.loop_count, 2)

    def test_nested_loops_filling_the_budget_exactly_are_both_written(self):
        # Outer {8}: 8, total 8. Inner {7}: 7 * 8 = 56, total 64 <= 64. Each outer
        # copy is ITER_MANDATORY 0, LOOP_INIT 1, 7 * (ITER_MANDATORY 1, CHAR a): 16
        # instructions. 1 + 8 * 16 + 1 = 130.
        expected = [loop_init(0)]
        for _ in range(8):
            expected += [mandatory(0), loop_init(1)] + [mandatory(1), char("a")] * 7
        expected.append(MATCH)
        self.assertEqual(len(expected), 130)
        program = self.assert_listing("(?:(?:a){7}){8}", expected)
        self.assertEqual(tuple(program.widened), ())

    def test_both_nested_loops_over_budget_are_both_widened(self):
        # Outer {100} costs 100 > 64: widened (its body a{100} cannot match empty).
        # It is then not written out, so the inner loop's cost is 100 alone, also
        # > 64: widened. The result is the exact program of (?:a+)+.
        program = self.assert_listing(
            "(?:a{100}){100}",
            [
                loop_init(0),  # 0
                loop_check(0, 1, None, True, 2, 9),  # 1
                loop_iter(0),  # 2
                loop_init(1),  # 3
                loop_check(1, 1, None, True, 5, 8),  # 4
                loop_iter(1),  # 5
                char("a"),  # 6
                jmp(4),  # 7
                jmp(1),  # 8
                MATCH,  # 9
            ],
        )
        self.assert_widened(program, [0, 1])

    def test_loops_inside_a_widened_loop_keep_the_outer_written_out_copies(self):
        # Regression from the M3 review, which found docs/05 section 4.3 saying the
        # loops inside a widened loop count with a multiplier of 1. They count with the
        # copies of the written-out loops around them: a widened loop adds none of its
        # own, but the copies outside it are still there.
        # Outer {2}: 2, total 2. Middle {70}: 70 * 2 = 140 > 64; its body ends in b,
        # so it is widened (loop 1). Inner {31}: 31 * 2 = 62, total 64: written out.
        program = build_program(parse("(?:(?:(?:a?){31}b){70}){2}"), analysis=True)
        self.assert_widened(program, [1])

    def test_inner_loop_under_a_widened_loop_still_overflows_by_the_outer_copies(self):
        # As above with {32}: 32 * 2 = 64, total 66 > 64. Its body a? can match the
        # empty string, so it cannot be widened. With a multiplier of 1 it would cost
        # 32, total 34, and be written out.
        error = self.assert_budget_exceeded(
            "(?:(?:(?:a?){32}b){70}){2}", "counted repeat copies"
        )
        self.assertEqual(error.value, 66)


# ---------------------------------------------------------------------------------
# Widening.


class WideningTests(AnalysisTestCase):
    def test_zero_to_hundred_widens_to_star(self):
        program = self.assert_listing("a{0,100}", one_char_natural_loop(0, True))
        self.assertEqual(tuple(program.widened), (0,))

    def test_three_to_hundred_widens_to_plus(self):
        # min(3, 1) = 1.
        program = self.assert_listing("a{3,100}", one_char_natural_loop(1, True))
        self.assertEqual(tuple(program.widened), (0,))

    def test_hundred_or_more_widens_to_plus(self):
        program = self.assert_listing("a{100,}", one_char_natural_loop(1, True))
        self.assertEqual(tuple(program.widened), (0,))

    def test_lazy_exact_hundred_widens_to_lazy_plus(self):
        program = self.assert_listing("a{100}?", one_char_natural_loop(1, False))
        self.assertEqual(tuple(program.widened), (0,))

    def test_lazy_zero_to_hundred_widens_to_lazy_star(self):
        program = self.assert_listing("a{0,100}?", one_char_natural_loop(0, False))
        self.assertEqual(tuple(program.widened), (0,))

    def test_one_to_hundred_widens_to_plus_at_absolute_addresses(self):
        program = self.assert_listing(
            "x(?:ab){1,100}y",
            [
                char("x"),  # 0
                loop_init(0),  # 1
                loop_check(0, 1, None, True, 3, 7),  # 2
                loop_iter(0),  # 3
                char("a"),  # 4
                char("b"),  # 5
                jmp(2),  # 6
                char("y"),  # 7: exit
                MATCH,  # 8
            ],
        )
        self.assertEqual(tuple(program.widened), (0,))

    def test_widened_capturing_group_keeps_its_saves(self):
        program = self.assert_listing(
            "(a){100}",
            [
                loop_init(0),  # 0
                loop_check(0, 1, None, True, 2, 7),  # 1
                loop_iter(0),  # 2
                save(0),  # 3
                char("a"),  # 4
                save(1),  # 5
                jmp(1),  # 6
                MATCH,  # 7
            ],
        )
        self.assertEqual(tuple(program.widened), (0,))
        self.assertEqual(program.group_count, 1)

    def test_assertion_beside_a_character_does_not_make_the_body_empty_matching(self):
        # \ba cannot match the empty string: the a must consume. So the loop widens.
        program = self.assert_listing(
            "(?:\\ba){100}",
            [
                loop_init(0),  # 0
                loop_check(0, 1, None, True, 2, 6),  # 1
                loop_iter(0),  # 2
                assertion(WORD_BOUNDARY),  # 3
                char("a"),  # 4
                jmp(1),  # 5
                MATCH,  # 6
            ],
        )
        self.assertEqual(tuple(program.widened), (0,))

    def test_body_with_a_plus_loop_is_not_empty_matching_and_widens(self):
        # a+ needs at least one a, so (?:a+){100} widens to the exact form of (?:a+)+.
        program = self.assert_listing(
            "(?:a+){100}",
            [
                loop_init(0),  # 0
                loop_check(0, 1, None, True, 2, 9),  # 1
                loop_iter(0),  # 2
                loop_init(1),  # 3
                loop_check(1, 1, None, True, 5, 8),  # 4
                loop_iter(1),  # 5
                char("a"),  # 6
                jmp(4),  # 7
                jmp(1),  # 8
                MATCH,  # 9
            ],
        )
        self.assertEqual(tuple(program.widened), (0,))

    def test_widened_loop_followed_by_a_natural_loop(self):
        program = self.assert_listing(
            "a{100}b*",
            [
                loop_init(0),  # 0
                loop_check(0, 1, None, True, 2, 5),  # 1
                loop_iter(0),  # 2
                char("a"),  # 3
                jmp(1),  # 4
                loop_init(1),  # 5
                loop_check(1, 0, None, True, 7, 10),  # 6
                loop_iter(1),  # 7
                char("b"),  # 8
                jmp(6),  # 9
                MATCH,  # 10
            ],
        )
        self.assertEqual(tuple(program.widened), (0,))
        self.assertEqual(program.loop_count, 2)

    def test_widened_loop_compiles_like_the_exact_natural_loop(self):
        # Widening "becomes the natural loop", which "compiles exactly as in the exact
        # program": so the result equals the exact program of the natural spelling.
        for counted, natural in (
            ("a{0,100}", "a*"),
            ("a{3,100}", "a+"),
            ("a{100,}", "a+"),
            ("a{100}?", "a+?"),
            ("x(?:a|bc){2,1000}y", "x(?:a|bc)+y"),
            ("(?:a[bc]){0,70}?d", "(?:a[bc])*?d"),
        ):
            with self.subTest(counted=counted):
                self.assertEqual(
                    analysis(counted).instructions, exact(natural).instructions
                )


# ---------------------------------------------------------------------------------
# Loops over budget whose body can match the empty string.


NULLABLE_OVER_BUDGET = (
    "(?:a|){100}",
    "(?:|a){100}",
    "(?:a*){100}",
    "(?:a?){65}",
    "(?:a{0}){100}",
    "(?:a{0,3}){100}",
    "(?:){100}",
    "(){100}",
    "(?:\\b){100}",
    # Unsatisfiable, but every assertion counts as able to match empty.
    "(?:\\b\\B){100}",
    "(?:^){100}",
    "(?:$){100}",
    "(?:\\B){0,100}",
    "(?:a|b?){70,}",
    # Cost 64 + 1 = 65 > 64.
    "(?:a?){64,}",
    "(?:a*){0,65}?",
    "x(?:a?){65}y",
    # Outer {8} written out (total 8); inner costs 8 * 8 = 64, total 72 > 64, and
    # its body (?:a|) can match empty.
    "(?:(?:a|){8}){8}",
)


class NullableOverBudgetTests(AnalysisTestCase):
    def test_nullable_body_over_budget_raises_for_counted_repeat_copies(self):
        for pattern in NULLABLE_OVER_BUDGET:
            with self.subTest(pattern=pattern):
                err = self.assert_budget_exceeded(pattern, COPIES_LIMIT)
                self.assertEqual(err.maximum, limits.MAX_COUNTED_COPIES)
                self.assertGreater(err.value, err.maximum)

    def test_the_same_patterns_compile_to_exact_programs(self):
        # The exact program keeps the counter, so these are within its limits.
        for pattern in NULLABLE_OVER_BUDGET:
            with self.subTest(pattern=pattern):
                program = exact(pattern)
                self.assertEqual(program.instructions[-1], MATCH)

    def test_nullable_body_within_budget_is_written_out(self):
        # Each copy of (?:a|) is SPLIT here+1, next; CHAR a; JMP end, and the empty
        # last option adds nothing, so next = end = the address after the JMP.
        program = self.assert_listing(
            "(?:a|){3}",
            [
                loop_init(0),  # 0
                mandatory(0),  # 1
                split(3, 5),  # 2
                char("a"),  # 3
                jmp(5),  # 4
                mandatory(0),  # 5
                split(7, 9),  # 6
                char("a"),  # 7
                jmp(9),  # 8
                mandatory(0),  # 9
                split(11, 13),  # 10
                char("a"),  # 11
                jmp(13),  # 12
                MATCH,  # 13
            ],
        )
        self.assertEqual(tuple(program.widened), ())

    def test_nullable_body_at_exactly_the_budget_is_written_out(self):
        # (?:a*){64} costs 64. Each copy is ITER_MANDATORY 0 plus the 5 instructions
        # of a* (loop 1), 6 in all: 1 + 64 * 6 + 1 = 386.
        program = analysis("(?:a*){64}")
        self.assertEqual(len(program.instructions), 386)
        self.assertEqual(tuple(program.widened), ())
        opcodes = [ins[0] for ins in program.instructions]
        self.assertEqual(opcodes.count("ITER_MANDATORY"), 64)
        self.assertEqual(opcodes.count("LOOP_INIT"), 65)

    def test_empty_group_within_budget_is_written_out(self):
        # (?:){2}: the body is empty, so each copy is ITER_MANDATORY alone.
        self.assert_listing("(?:){2}", [loop_init(0), mandatory(0), mandatory(0), MATCH])


# ---------------------------------------------------------------------------------
# The error type.


class AnalysisBudgetExceededTypeTests(AnalysisTestCase):
    def test_is_a_sisyphus_error(self):
        self.assertTrue(issubclass(AnalysisBudgetExceeded, SisyphusError))

    def test_is_not_a_pattern_error_or_too_large(self):
        # The pattern itself was within limits: the analysis could not finish.
        self.assertFalse(issubclass(AnalysisBudgetExceeded, PatternError))
        self.assertFalse(issubclass(AnalysisBudgetExceeded, TooLarge))

    def test_carries_limit_value_and_maximum(self):
        err = self.assert_budget_exceeded("(?:a|){100}", COPIES_LIMIT)
        self.assertIsInstance(err, SisyphusError)
        self.assertNotIsInstance(err, PatternError)
        self.assertIsInstance(err.value, int)
        self.assertIsInstance(err.maximum, int)
        self.assertEqual(err.maximum, 64)

    def test_counted_copies_limit_name_is_the_one_in_limits(self):
        self.assertEqual(COPIES_LIMIT, "counted repeat copies")
        self.assertEqual(SIZE_LIMIT, "program size")


# ---------------------------------------------------------------------------------
# Program size.


class AnalysisProgramSizeTests(AnalysisTestCase):
    """``(?:a{311}...){64}`` with a literal prefix. The body is 311 CHARs, so each copy
    is ITER_MANDATORY plus 311 CHARs = 312 instructions, and 64 copies are
    64 * 312 = 19,968. With LOOP_INIT and MATCH that is 19,970; a prefix of 30 CHARs
    brings it to exactly 20,000, and 31 to 20,001. The exact program of the 31-prefix
    pattern is 31 + LOOP_INIT + LOOP_CHECK + LOOP_ITER + 311 + JMP + MATCH = 347.
    The loop costs 64 copies, within the copy budget, so only the size limit is
    involved."""

    BODY = 311

    def pattern(self, prefix: int) -> str:
        return "b" * prefix + "(?:" + "a" * self.BODY + "){64}"

    def test_program_of_exactly_the_size_limit_builds(self):
        a_set = CharSet.of("a")
        expected = [char("b")] * 30 + [loop_init(0)]
        for _ in range(64):
            expected.append(mandatory(0))
            expected += [("CHAR", a_set)] * self.BODY
        expected.append(MATCH)
        self.assertEqual(len(expected), limits.MAX_PROGRAM_SIZE)
        self.assert_listing(self.pattern(30), expected)

    def test_program_one_over_the_size_limit_raises_analysis_budget_exceeded(self):
        err = self.assert_budget_exceeded(self.pattern(31), SIZE_LIMIT)
        self.assertNotIsInstance(err, PatternError)
        self.assertEqual(err.maximum, limits.MAX_PROGRAM_SIZE)
        self.assertGreater(err.value, limits.MAX_PROGRAM_SIZE)

    def test_exact_program_of_the_same_pattern_compiles(self):
        program = exact(self.pattern(31))
        self.assertEqual(len(program.instructions), 347)


# ---------------------------------------------------------------------------------
# The two analysis-only opcodes.


COUNTED_PATTERNS = (
    "a{2}",
    "a{2,3}",
    "a{0,2}",
    "a{2,}",
    "a{2,3}?",
    "(?:ab){2}",
    "(a){2}",
    "(?:a*){2}",
    "a{64}",
    "a{65}",
    "a{1000}",
    "(?:a|){100}",
    "(?:(?:a){8}){8}",
    "x(?:a|b){2,3}y",
)


class IterOpcodeTests(AnalysisTestCase):
    def test_opcode_constants_exist(self):
        self.assertEqual(program_module.ITER_MANDATORY, "ITER_MANDATORY")
        self.assertEqual(program_module.ITER_OPTIONAL, "ITER_OPTIONAL")

    def test_exact_programs_never_contain_iter_opcodes(self):
        for pattern in COUNTED_PATTERNS:
            with self.subTest(pattern=pattern):
                opcodes = {ins[0] for ins in exact(pattern).instructions}
                self.assertFalse(opcodes & ITER_OPCODES)

    def test_written_out_programs_contain_them(self):
        self.assertIn(mandatory(0), analysis("a{2}").instructions)
        self.assertIn(optional(0), analysis("a{0,2}").instructions)


# ---------------------------------------------------------------------------------
# Nesting depth.


def natural_plus_core(start: int, depth: int) -> list:
    """The exact listing of ``(?:(?:...a...)+)+`` with ``depth`` nested ``+`` loops,
    ids 1..depth from the outside in, starting at address ``start``.

    Level j (1-based) opens at start + 3(j-1) with LOOP_INIT j, LOOP_CHECK j (its head)
    and LOOP_ITER j. CHAR a follows at start + 3*depth. Then the back jumps close the
    levels from the inside out: level j's JMP is at start + 3*depth + 1 + (depth - j),
    and its exit is the address after that JMP.
    """
    listing = []
    char_address = start + 3 * depth
    for level in range(1, depth + 1):
        head = start + 3 * (level - 1) + 1
        back_jump = char_address + 1 + (depth - level)
        listing += [
            loop_init(level),
            loop_check(level, 1, None, True, head + 1, back_jump + 1),
            loop_iter(level),
        ]
    listing.append(char("a"))
    for level in range(depth, 0, -1):
        listing.append(jmp(start + 3 * (level - 1) + 1))
    return listing


class DeepNestingTests(AnalysisTestCase):
    DEPTH = limits.MAX_NESTING_DEPTH

    def test_core_helper_matches_the_exact_program_at_depth_two(self):
        # Checks the helper itself against the hand listing of (?:(?:a)+)+ in
        # tests/test_program.py's scheme: 0 LOOP_INIT 1, 1 LOOP_CHECK 1 (2, 9),
        # 2 LOOP_ITER 1, 3 LOOP_INIT 2, 4 LOOP_CHECK 2 (5, 8), 5 LOOP_ITER 2,
        # 6 CHAR a, 7 JMP 4, 8 JMP 1.
        self.assertEqual(
            natural_plus_core(0, 2),
            [
                loop_init(1),
                loop_check(1, 1, None, True, 2, 9),
                loop_iter(1),
                loop_init(2),
                loop_check(2, 1, None, True, 5, 8),
                loop_iter(2),
                char("a"),
                jmp(4),
                jmp(1),
            ],
        )

    def outer_counted_pattern(self) -> str:
        # 200 nested groups: the outermost gets {2}, the 199 inside it get +.
        return "(?:" * self.DEPTH + "a" + ")+" * (self.DEPTH - 1) + "){2}"

    def outer_counted_listing(self) -> list:
        # Outer {2} is loop 0 and costs 2. Each copy is ITER_MANDATORY 0 plus the
        # 199-level core of 199 * 4 + 1 = 797 instructions: 798. Copies start at 1
        # and 799; MATCH is at 1597, so 1,598 instructions in all.
        core_depth = self.DEPTH - 1
        listing = [loop_init(0)]
        for copy_start in (1, 799):
            listing.append(mandatory(0))
            listing += natural_plus_core(copy_start + 1, core_depth)
        listing.append(MATCH)
        return listing

    def test_counted_loop_around_the_deepest_nesting_is_written_out(self):
        expected = self.outer_counted_listing()
        self.assertEqual(len(expected), 1598)
        program = self.assert_listing(self.outer_counted_pattern(), expected)
        self.assertEqual(program.loop_count, self.DEPTH)
        self.assertEqual(tuple(program.widened), ())

    def test_deepest_nesting_needs_no_stack_frame_per_level(self):
        parsed = parse(self.outer_counted_pattern())
        default_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(frames_in_use() + 100)
        try:
            program = build_program(parsed, analysis=True)
        finally:
            sys.setrecursionlimit(default_limit)
        self.assertEqual(len(program.instructions), 1598)

    def test_two_hundred_nested_counted_loops_exceed_the_program_size(self):
        # (?:(?:...a...){2}...){2} with 200 levels, ids 0..199 from the outside in.
        # Running total: ids 0..4 cost 2, 4, 8, 16, 32 (each 2 times the copies of
        # the written-out loops around it), totals 2, 6, 14, 30, 62. Id 5 costs
        # 2 * 32 = 64: total 126 > 64, widened (body contains a, so not empty).
        # Every later id also has the 32 copies of ids 0..4 around it, so costs 64
        # and is widened however the widened ones are counted.
        # Sizes: the widened core, ids 5..199, is 195 * 4 + 1 = 781. A written-out
        # level of {2} is LOOP_INIT + 2 * (ITER_MANDATORY + inner) = 3 + 2 * inner:
        # id 4: 1,565; id 3: 3,133; id 2: 6,269; id 1: 12,541; id 0: 25,085. Plus
        # MATCH, 25,086 > 20,000. The exact program is 200 * 4 + 2 = 802.
        pattern = "(?:" * self.DEPTH + "a" + "){2}" * self.DEPTH
        self.assertEqual(len(exact(pattern).instructions), 802)
        parsed = parse(pattern)
        default_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(frames_in_use() + 100)
        try:
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                build_program(parsed, analysis=True)
        finally:
            sys.setrecursionlimit(default_limit)
        self.assertEqual(caught.exception.limit, SIZE_LIMIT)
        self.assertGreater(caught.exception.value, limits.MAX_PROGRAM_SIZE)


# ---------------------------------------------------------------------------------
# Generated trees.


def is_counted(node: Repeat) -> bool:
    """Section 4.3: minimum 2 or more, or a finite maximum of 2 or more."""
    return node.min >= 2 or (node.max is not None and node.max >= 2)


def children(node: Node) -> tuple:
    if isinstance(node, Cat):
        return tuple(node.items)
    if isinstance(node, Alt):
        return tuple(node.options)
    if isinstance(node, (Group, Repeat)):
        return (node.body,)
    return ()


def preorder(tree: Node) -> List[Node]:
    nodes = []
    stack = [tree]
    while stack:
        node = stack.pop()
        nodes.append(node)
        stack.extend(reversed(children(node)))
    return nodes


def can_match_empty(tree: Node) -> Dict[int, bool]:
    """Whether each node (keyed by ``id``) can match the empty string, read from the
    tree with every assertion counted as able to (section 4.3). Post-order, no
    recursion."""
    result: Dict[int, bool] = {}
    stack = [(tree, False)]
    while stack:
        node, expanded = stack.pop()
        if not expanded:
            stack.append((node, True))
            stack.extend((child, False) for child in children(node))
            continue
        if isinstance(node, (Empty, Assert)):
            value = True
        elif isinstance(node, Char):
            value = False
        elif isinstance(node, Cat):
            value = all(result[id(item)] for item in node.items)
        elif isinstance(node, Alt):
            value = any(result[id(option)] for option in node.options)
        elif isinstance(node, Group):
            value = result[id(node.body)]
        else:
            value = node.min == 0 or result[id(node.body)]
        result[id(node)] = value
    return result


def instruction_targets(instruction: tuple) -> tuple:
    opcode = instruction[0]
    if opcode == "SPLIT":
        return (instruction[1], instruction[2])
    if opcode == "JMP":
        return (instruction[1],)
    if opcode == "LOOP_CHECK":
        return (instruction[5], instruction[6])
    return ()


ANALYSIS_OPCODES = frozenset(
    (
        "CHAR",
        "SPLIT",
        "JMP",
        "ASSERT",
        "SAVE",
        "LOOP_INIT",
        "LOOP_CHECK",
        "LOOP_ITER",
        "ITER_MANDATORY",
        "ITER_OPTIONAL",
        "MATCH",
    )
)


class GeneratedPatternTests(AnalysisTestCase):
    """For generated trees, properties that follow from section 4.3 without computing
    the budget: the exact program never has the analysis opcodes; with no counted
    loop the two programs are equal; otherwise the analysis program either raises
    ``AnalysisBudgetExceeded`` (copies only if some counted loop's body can match
    empty) or keeps every structural invariant below."""

    DEFAULT_COUNT = 300

    def generated(self):
        count = support.fuzz_count(self.DEFAULT_COUNT)
        for generated in support.generate_patterns(support.FUZZ_SEED + 13, count):
            yield ParsedPattern(
                generated.tree,
                generated.flags,
                generated.group_count,
                generated.group_names,
            )

    def test_generated_trees(self):
        checked = 0
        # How many trees reached each kind of check. Without these counts the test
        # would pass unchanged if the generator stopped producing counted loops, since
        # every tree would then take the "no counted loop" branch.
        outcomes: Dict[str, int] = {}
        count = support.fuzz_count(self.DEFAULT_COUNT)
        for parsed in self.generated():
            try:
                exact_program = build_program(parsed)
            except TooLarge:
                continue
            nodes = preorder(parsed.tree)
            repeats = [node for node in nodes if isinstance(node, Repeat)]
            with self.subTest(tree=repr(parsed.tree), flags=parsed.flags):
                outcome = self.check_one(parsed, exact_program, repeats)
                outcomes[outcome] = outcomes.get(outcome, 0) + 1
                checked += 1
        self.assertGreater(checked, 0)
        if count >= self.DEFAULT_COUNT:
            # At the default size the corpus must exercise both written-out and widened
            # loops, not only patterns without counted loops.
            self.assertGreater(outcomes.get("written out", 0), 0, outcomes)
            self.assertGreater(outcomes.get("widened", 0), 0, outcomes)

    def check_one(self, parsed: ParsedPattern, exact_program: Program, repeats) -> str:
        exact_opcodes = {ins[0] for ins in exact_program.instructions}
        self.assertFalse(exact_opcodes & ITER_OPCODES)
        # Loop ids follow the exact program: the k-th Repeat in pre-order is loop k.
        self.assertEqual(len(repeats), exact_program.loop_count)
        counted_ids = {k for k, node in enumerate(repeats) if is_counted(node)}
        if not counted_ids:
            self.assertEqual(build_program(parsed, analysis=True), exact_program)
            return "no counted loop"
        try:
            program = build_program(parsed, analysis=True)
        except AnalysisBudgetExceeded as err:
            self.assertIn(err.limit, (COPIES_LIMIT, SIZE_LIMIT))
            self.assertGreater(err.value, err.maximum)
            if err.limit == COPIES_LIMIT:
                empty = can_match_empty(parsed.tree)
                self.assertTrue(
                    any(empty[id(repeats[k].body)] for k in counted_ids),
                    "copies budget raised although no counted body can match empty",
                )
            return "budget exceeded"
        self.check_structure(program, exact_program, repeats, counted_ids)
        if program.widened:
            return "widened"
        return "written out"

    def check_structure(self, program, exact_program, repeats, counted_ids) -> None:
        instructions = program.instructions
        size = len(instructions)
        self.assertLessEqual(size, limits.MAX_PROGRAM_SIZE)
        self.assertEqual(program.group_count, exact_program.group_count)
        self.assertEqual(program.loop_count, exact_program.loop_count)
        self.assertEqual(program.word, exact_program.word)
        self.assertEqual(instructions[-1], MATCH)
        self.assertEqual(sum(1 for ins in instructions if ins[0] == "MATCH"), 1)
        for ins in instructions:
            self.assertIn(ins[0], ANALYSIS_OPCODES)
            for target in instruction_targets(ins):
                self.assertTrue(0 <= target < size, ins)

        widened = list(program.widened)
        self.assertEqual(len(widened), len(set(widened)))
        self.assertTrue(set(widened) <= counted_ids)

        # Each id's first LOOP_INIT appears in exact order: copies keep ids in place.
        first_seen: List[int] = []
        tallies: Dict[int, Dict[str, int]] = {}
        for ins in instructions:
            if ins[0] in ("LOOP_INIT", "LOOP_CHECK", "LOOP_ITER") or ins[0] in ITER_OPCODES:
                loop = ins[1]
                tally = tallies.setdefault(loop, {})
                tally[ins[0]] = tally.get(ins[0], 0) + 1
                if ins[0] == "LOOP_INIT" and loop not in first_seen:
                    first_seen.append(loop)
        self.assertEqual(first_seen, list(range(exact_program.loop_count)))

        checks: Dict[int, Optional[tuple]] = {}
        for ins in instructions:
            if ins[0] == "LOOP_CHECK":
                loop = ins[1]
                fields = (ins[2], ins[3], ins[4])
                self.assertEqual(checks.setdefault(loop, fields), fields)

        for loop, node in enumerate(repeats):
            tally = tallies[loop]
            inits = tally["LOOP_INIT"]
            written_out = loop in counted_ids and loop not in widened
            if written_out:
                # One activation per LOOP_INIT, each with min mandatory copies and
                # max - min optional copies, or one optional loop with no maximum.
                optional_per = 1 if node.max is None else node.max - node.min
                self.assertEqual(tally.get("ITER_MANDATORY", 0), node.min * inits)
                self.assertEqual(tally.get("ITER_OPTIONAL", 0), optional_per * inits)
                self.assertNotIn("LOOP_CHECK", tally)
                self.assertNotIn("LOOP_ITER", tally)
                continue
            self.assertEqual(tally.get("LOOP_CHECK"), inits)
            self.assertEqual(tally.get("LOOP_ITER"), inits)
            self.assertNotIn("ITER_MANDATORY", tally)
            self.assertNotIn("ITER_OPTIONAL", tally)
            if loop in widened:
                self.assertEqual(checks[loop], (min(node.min, 1), None, node.greedy))
            else:
                self.assertEqual(checks[loop], (node.min, node.max, node.greedy))


if __name__ == "__main__":
    unittest.main()
