"""The compiler on small patterns: ``build_program`` emits exactly the listing that the
compile scheme in docs/05-architecture.md section 4.3 prescribes.

Every expected listing is written out by hand from that scheme, instruction by
instruction, with the address of each instruction in a comment, so a reader can check
each ``SPLIT``, ``JMP`` and ``LOOP_CHECK`` target against the rules without running
anything. No expected value comes from running ``sisyphus.program``. The rules used:

- ``Char`` is ``CHAR``; ``Cat`` is its items in order; ``Empty`` is nothing.
- An ``Alt`` of n options is, for each option but the last, ``SPLIT here+1, next``,
  the option, ``JMP end``; then the last option. ``next`` is the address after that
  option's ``JMP``; ``end`` is the address after the last option.
- A capturing group k is ``SAVE 2k-2``, body, ``SAVE 2k-1``; a non-capturing group is
  its body alone.
- An assertion is ``ASSERT kind`` with the kind from ``sisyphus.syntax``.
- A repeat is ``LOOP_INIT L``, ``head: LOOP_CHECK L, min, max, greedy, body, exit``,
  ``body: LOOP_ITER L``, the body, ``JMP head``, and ``exit`` is the next address.
  Loops are numbered from 0 in the order their ``LOOP_INIT`` appears.
- The program ends with ``MATCH``.

Trees come from ``sisyphus.parser.parse``, whose output is tested on its own in
tests/test_parser_accepts.py. Character sets are built with ``sisyphus.charset``.
"""

from __future__ import annotations

import inspect
import sys
import unittest

from sisyphus import limits
from sisyphus.charset import CharSet, word_class
from sisyphus.errors import TooLarge
from sisyphus.parser import parse
from sisyphus.program import Program, build_program, widened_bound
from sisyphus.syntax import (
    BOS,
    DOLLAR,
    EOS,
    LINE_END,
    LINE_START,
    NOT_WORD_BOUNDARY,
    WORD_BOUNDARY,
)

MATCH = ("MATCH",)


def char(chars: str) -> tuple:
    """``CHAR`` for one position matching any of ``chars``."""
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


def compile_pattern(pattern: str, flags: str = "") -> Program:
    return build_program(parse(pattern, flags))


def frames_in_use() -> int:
    """How many Python frames are on the stack, this function's own included."""
    count = 0
    frame = inspect.currentframe()
    while frame is not None:
        count += 1
        frame = frame.f_back
    return count


def deepest_pattern(depth: int) -> str:
    # The same shape tests/test_syntax.py uses: each level adds a Group, a Repeat, an
    # Alt and two Cats, which maximises tree nodes per level of nesting.
    return "(?:x|y" * depth + "a" + ")*b" * depth


class ProgramTestCase(unittest.TestCase):
    def assert_listing(self, pattern: str, expected, flags: str = "") -> None:
        program = compile_pattern(pattern, flags)
        self.assertEqual(program.instructions, tuple(expected))


class BasicListingTests(ProgramTestCase):
    def test_empty_pattern_is_just_match(self):
        self.assert_listing("", [MATCH])

    def test_one_character_is_char_then_match(self):
        self.assert_listing("a", [char("a"), MATCH])

    def test_concatenation_emits_items_in_order(self):
        self.assert_listing("abc", [char("a"), char("b"), char("c"), MATCH])

    def test_class_compiles_to_one_char_with_its_whole_set(self):
        self.assert_listing("[a-c]", [("CHAR", CharSet.range(ord("a"), ord("c"))), MATCH])

    def test_instructions_are_a_tuple_of_plain_tuples_with_opcode_first(self):
        program = compile_pattern("(a|b)*c$")
        self.assertIs(type(program.instructions), tuple)
        for instruction in program.instructions:
            with self.subTest(instruction=instruction):
                self.assertIs(type(instruction), tuple)
                self.assertIs(type(instruction[0]), str)


class AlternationTests(ProgramTestCase):
    # The options below are two characters long on purpose: CPython's _parse_sub turns
    # an alternation of single characters into one character set (a|b is IN [a, b] in
    # its parse dump), so only options like ab|cd stay a BRANCH and reach the compiler
    # as an Alt.
    def test_alternation_of_two_splits_to_both_options_and_jumps_to_end(self):
        self.assert_listing(
            "ab|cd",
            [
                split(1, 4),  # 0: first option at 1; next = after the JMP at 3
                char("a"),  # 1
                char("b"),  # 2
                jmp(6),  # 3: end = after the last option
                char("c"),  # 4: last option, no SPLIT, no JMP
                char("d"),  # 5
                MATCH,  # 6
            ],
        )

    def test_alternation_of_three_chains_splits_and_all_jumps_reach_the_end(self):
        self.assert_listing(
            "ab|cd|ef",
            [
                split(1, 4),  # 0
                char("a"),  # 1
                char("b"),  # 2
                jmp(10),  # 3
                split(5, 8),  # 4: second option's SPLIT, here+1 = 5
                char("c"),  # 5
                char("d"),  # 6
                jmp(10),  # 7
                char("e"),  # 8: last option
                char("f"),  # 9
                MATCH,  # 10: end
            ],
        )

    def test_alternation_of_single_characters_is_one_char(self):
        # CPython's parse dump of a|b is one IN [LITERAL a, LITERAL b], and of a|b|c one
        # IN of three literals: no BRANCH, so no SPLIT.
        self.assert_listing("a|b", [char("ab"), MATCH])
        self.assert_listing("a|b|c", [char("abc"), MATCH])

    def test_alternation_addresses_are_absolute_inside_a_concatenation(self):
        self.assert_listing(
            "x(?:a|bc)y",
            [
                char("x"),  # 0
                split(2, 4),  # 1
                char("a"),  # 2
                jmp(6),  # 3
                char("b"),  # 4
                char("c"),  # 5
                char("y"),  # 6: end of the alternation
                MATCH,  # 7
            ],
        )

    def test_empty_last_option_emits_nothing_after_the_jump(self):
        # a| is Alt(Char a, Empty); the empty option compiles to no instructions, so
        # next and end are the same address.
        self.assert_listing("a|", [split(1, 3), char("a"), jmp(3), MATCH])

    def test_empty_first_option_is_a_split_straight_to_its_jump(self):
        # |a is Alt(Empty, Char a).
        self.assert_listing("|a", [split(1, 2), jmp(3), char("a"), MATCH])


class GroupTests(ProgramTestCase):
    def test_group_one_saves_slots_zero_and_one(self):
        self.assert_listing("(a)", [save(0), char("a"), save(1), MATCH])

    def test_group_two_saves_slots_two_and_three(self):
        self.assert_listing(
            "(a)(b)", [save(0), char("a"), save(1), save(2), char("b"), save(3), MATCH]
        )

    def test_nested_group_saves_inside_the_outer_groups_slots(self):
        # Group 1 is the outer one: it opens first.
        self.assert_listing(
            "(a(b))", [save(0), char("a"), save(2), char("b"), save(3), save(1), MATCH]
        )

    def test_group_after_a_nested_pair_is_group_three(self):
        self.assert_listing(
            "((a)b)(c)",
            [
                save(0),  # group 1 start
                save(2),  # group 2 start
                char("a"),
                save(3),  # group 2 end
                char("b"),
                save(1),  # group 1 end
                save(4),  # group 3 start
                char("c"),
                save(5),  # group 3 end
                MATCH,
            ],
        )

    def test_empty_group_still_saves_both_slots(self):
        self.assert_listing("()", [save(0), save(1), MATCH])

    def test_named_group_compiles_like_a_numbered_group(self):
        self.assert_listing("(?P<word>a)", [save(0), char("a"), save(1), MATCH])

    def test_non_capturing_group_emits_no_save(self):
        self.assert_listing("(?:ab)", [char("a"), char("b"), MATCH])

    def test_non_capturing_group_does_not_take_a_group_number(self):
        self.assert_listing("(?:a)(b)", [char("a"), save(0), char("b"), save(1), MATCH])

    def test_alternation_inside_a_group_sits_between_the_saves(self):
        self.assert_listing(
            "(ab|cd)",
            [
                save(0),  # 0
                split(2, 5),  # 1
                char("a"),  # 2
                char("b"),  # 3
                jmp(7),  # 4
                char("c"),  # 5
                char("d"),  # 6
                save(1),  # 7: end of the alternation
                MATCH,  # 8
            ],
        )

    def test_group_count_counts_capturing_groups_only(self):
        self.assertEqual(compile_pattern("(a)(?:b)(?P<n>c)").group_count, 2)

    def test_group_count_includes_nested_groups(self):
        self.assertEqual(compile_pattern("((a))").group_count, 2)

    def test_group_count_of_pattern_without_groups_is_zero(self):
        self.assertEqual(compile_pattern("a|b").group_count, 0)


class AssertionTests(ProgramTestCase):
    def test_caret_is_bos_assert(self):
        self.assert_listing("^", [assertion(BOS), MATCH])

    def test_dollar_is_dollar_assert(self):
        self.assert_listing("$", [assertion(DOLLAR), MATCH])

    def test_backslash_a_is_bos_assert(self):
        self.assert_listing("\\A", [assertion(BOS), MATCH])

    def test_backslash_capital_z_is_eos_assert(self):
        self.assert_listing("\\Z", [assertion(EOS), MATCH])

    def test_backslash_b_is_word_boundary_assert(self):
        self.assert_listing("\\b", [assertion(WORD_BOUNDARY), MATCH])

    def test_backslash_capital_b_is_not_word_boundary_assert(self):
        self.assert_listing("\\B", [assertion(NOT_WORD_BOUNDARY), MATCH])

    def test_caret_under_multiline_is_line_start_assert(self):
        self.assert_listing("^", [assertion(LINE_START), MATCH], flags="m")

    def test_dollar_under_multiline_is_line_end_assert(self):
        self.assert_listing("$", [assertion(LINE_END), MATCH], flags="m")

    def test_backslash_a_and_z_ignore_multiline(self):
        self.assert_listing("\\A\\Z", [assertion(BOS), assertion(EOS), MATCH], flags="m")

    def test_assertions_sit_in_sequence_with_characters(self):
        self.assert_listing("^a$", [assertion(BOS), char("a"), assertion(DOLLAR), MATCH])


class WordSetTests(ProgramTestCase):
    def test_word_set_is_unicode_word_class_by_default(self):
        self.assertEqual(compile_pattern("\\b").word, word_class(False))

    def test_word_set_is_ascii_word_class_under_flag_a(self):
        self.assertEqual(compile_pattern("\\b", flags="a").word, word_class(True))

    def test_word_set_is_ascii_word_class_under_inline_flag_a(self):
        self.assertEqual(compile_pattern("(?a)\\b").word, word_class(True))

    def test_word_set_is_set_even_without_word_boundaries(self):
        self.assertEqual(compile_pattern("a", flags="a").word, word_class(True))

    def test_the_two_word_sets_differ(self):
        # Guards the three tests above against passing because the sets coincide.
        # U+00E9 is a word character for re without ASCII and not with it:
        # re.fullmatch(r"\w", "\xe9") with and without re.A on 3.10.22, 3.12.15, 3.14.7.
        self.assertTrue(word_class(False).contains(0xE9))
        self.assertFalse(word_class(True).contains(0xE9))


class QuantifierTests(ProgramTestCase):
    """Each quantifier form on one character. The listing is always:

    0 LOOP_INIT 0
    1 LOOP_CHECK 0, min, max, greedy, body=2, exit=5
    2 LOOP_ITER 0
    3 CHAR a
    4 JMP 1
    5 MATCH
    """

    def assert_one_char_loop(self, pattern: str, low, high, greedy: bool) -> None:
        self.assert_listing(
            pattern,
            [
                loop_init(0),
                loop_check(0, low, high, greedy, 2, 5),
                loop_iter(0),
                char("a"),
                jmp(1),
                MATCH,
            ],
        )

    def test_question_mark_is_loop_zero_to_one(self):
        self.assert_one_char_loop("a?", 0, 1, True)

    def test_star_is_loop_zero_to_unbounded(self):
        self.assert_one_char_loop("a*", 0, None, True)

    def test_plus_is_loop_one_to_unbounded(self):
        self.assert_one_char_loop("a+", 1, None, True)

    def test_exact_count_is_loop_with_min_equal_to_max(self):
        self.assert_one_char_loop("a{3}", 3, 3, True)

    def test_range_count_is_loop_with_both_bounds(self):
        self.assert_one_char_loop("a{2,5}", 2, 5, True)

    def test_open_ended_count_has_max_none(self):
        self.assert_one_char_loop("a{2,}", 2, None, True)

    def test_count_with_only_upper_bound_has_min_zero(self):
        self.assert_one_char_loop("a{,4}", 0, 4, True)

    def test_count_of_zero_is_still_a_loop(self):
        self.assert_one_char_loop("a{0}", 0, 0, True)

    def test_lazy_question_mark_is_not_greedy(self):
        self.assert_one_char_loop("a??", 0, 1, False)

    def test_lazy_star_is_not_greedy(self):
        self.assert_one_char_loop("a*?", 0, None, False)

    def test_lazy_plus_is_not_greedy(self):
        self.assert_one_char_loop("a+?", 1, None, False)

    def test_lazy_exact_count_is_not_greedy(self):
        self.assert_one_char_loop("a{3}?", 3, 3, False)

    def test_lazy_range_count_is_not_greedy(self):
        self.assert_one_char_loop("a{2,5}?", 2, 5, False)

    def test_lazy_open_ended_count_is_not_greedy(self):
        self.assert_one_char_loop("a{2,}?", 2, None, False)

    def test_lazy_count_with_only_upper_bound_is_not_greedy(self):
        self.assert_one_char_loop("a{,4}?", 0, 4, False)

    def test_counted_repeat_is_not_unrolled(self):
        self.assertEqual(
            len(compile_pattern("a{1000}").instructions),
            len(compile_pattern("a*").instructions),
        )

    def test_large_count_appears_only_as_loop_check_operands(self):
        self.assert_one_char_loop("a{1000}", 1000, 1000, True)


class LoopLayoutTests(ProgramTestCase):
    def test_loop_after_a_prefix_has_absolute_addresses(self):
        self.assert_listing(
            "xa*",
            [
                char("x"),  # 0
                loop_init(0),  # 1
                loop_check(0, 0, None, True, 3, 6),  # 2: head
                loop_iter(0),  # 3: body
                char("a"),  # 4
                jmp(2),  # 5: back to head
                MATCH,  # 6: exit
            ],
        )

    def test_loop_exit_is_the_instruction_after_the_back_jump(self):
        self.assert_listing(
            "(?:ab)*c",
            [
                loop_init(0),  # 0
                loop_check(0, 0, None, True, 2, 6),  # 1
                loop_iter(0),  # 2
                char("a"),  # 3
                char("b"),  # 4
                jmp(1),  # 5
                char("c"),  # 6: exit
                MATCH,  # 7
            ],
        )

    def test_capturing_group_saves_sit_inside_the_loop_body(self):
        self.assert_listing(
            "(a)*",
            [
                loop_init(0),  # 0
                loop_check(0, 0, None, True, 2, 7),  # 1
                loop_iter(0),  # 2
                save(0),  # 3
                char("a"),  # 4
                save(1),  # 5
                jmp(1),  # 6
                MATCH,  # 7
            ],
        )

    def test_alternation_inside_a_loop_jumps_to_the_back_jump(self):
        self.assert_listing(
            "(?:ab|cd)*",
            [
                loop_init(0),  # 0
                loop_check(0, 0, None, True, 2, 10),  # 1
                loop_iter(0),  # 2
                split(4, 7),  # 3
                char("a"),  # 4
                char("b"),  # 5
                jmp(9),  # 6: end of the alternation is the loop's JMP
                char("c"),  # 7
                char("d"),  # 8
                jmp(1),  # 9
                MATCH,  # 10
            ],
        )

    def test_loop_inside_an_alternative_is_followed_by_the_alternatives_jump(self):
        self.assert_listing(
            "a*|b",
            [
                split(1, 7),  # 0
                loop_init(0),  # 1
                loop_check(0, 0, None, True, 3, 6),  # 2
                loop_iter(0),  # 3
                char("a"),  # 4
                jmp(2),  # 5
                jmp(8),  # 6: loop exit is the alternative's JMP to end
                char("b"),  # 7
                MATCH,  # 8
            ],
        )

    def test_nested_loops_number_the_outer_loop_first(self):
        # The outer LOOP_INIT appears first, so it is loop 0, although the inner loop
        # is finished compiling first.
        self.assert_listing(
            "(?:a{2,3})+",
            [
                loop_init(0),  # 0
                loop_check(0, 1, None, True, 2, 9),  # 1
                loop_iter(0),  # 2
                loop_init(1),  # 3
                loop_check(1, 2, 3, True, 5, 8),  # 4
                loop_iter(1),  # 5
                char("a"),  # 6
                jmp(4),  # 7
                jmp(1),  # 8: inner exit, the outer back jump
                MATCH,  # 9
            ],
        )

    def test_sequential_loops_are_numbered_left_to_right(self):
        self.assert_listing(
            "a*b+",
            [
                loop_init(0),  # 0
                loop_check(0, 0, None, True, 2, 5),  # 1
                loop_iter(0),  # 2
                char("a"),  # 3
                jmp(1),  # 4
                loop_init(1),  # 5: exit of loop 0
                loop_check(1, 1, None, True, 7, 10),  # 6
                loop_iter(1),  # 7
                char("b"),  # 8
                jmp(6),  # 9
                MATCH,  # 10
            ],
        )

    def test_loop_after_a_nested_pair_takes_the_next_number(self):
        # Pre-order: outer (?:...)* is 0, inner a* is 1, the following b* is 2.
        self.assert_listing(
            "(?:a*)*b*",
            [
                loop_init(0),  # 0
                loop_check(0, 0, None, True, 2, 9),  # 1
                loop_iter(0),  # 2
                loop_init(1),  # 3
                loop_check(1, 0, None, True, 5, 8),  # 4
                loop_iter(1),  # 5
                char("a"),  # 6
                jmp(4),  # 7
                jmp(1),  # 8
                loop_init(2),  # 9
                loop_check(2, 0, None, True, 11, 14),  # 10
                loop_iter(2),  # 11
                char("b"),  # 12
                jmp(10),  # 13
                MATCH,  # 14
            ],
        )

    def test_loop_count_of_pattern_without_loops_is_zero(self):
        self.assertEqual(compile_pattern("(a|b)c").loop_count, 0)

    def test_loop_count_counts_sequential_loops(self):
        self.assertEqual(compile_pattern("a*b+").loop_count, 2)

    def test_loop_count_counts_nested_and_sequential_loops(self):
        self.assertEqual(compile_pattern("(?:a*b?)*c{2}").loop_count, 4)

    def test_loop_count_counts_counted_repeats_once_each(self):
        self.assertEqual(compile_pattern("a{1000}").loop_count, 1)


class ProgramSizeLimitTests(ProgramTestCase):
    """A program of exactly ``MAX_PROGRAM_SIZE`` instructions builds; one more raises
    ``TooLarge``. By the scheme, ``a*`` is 5 instructions (LOOP_INIT, LOOP_CHECK,
    LOOP_ITER, CHAR, JMP) from 2 pattern characters, the densest form available, and
    ``a`` is 1. So 3,999 copies of ``a*`` plus 4 of ``a`` plus ``MATCH`` is
    19,995 + 4 + 1 = 20,000 instructions, from an 8,002-character pattern, well under
    the 10,000-character pattern length limit."""

    LOOPS = 3_999

    def at_limit_pattern(self) -> str:
        return "a*" * self.LOOPS + "aaaa"

    def test_limit_value_is_the_one_this_arithmetic_assumes(self):
        self.assertEqual(limits.MAX_PROGRAM_SIZE, 20_000)
        self.assertLessEqual(len(self.at_limit_pattern() + "a"), limits.MAX_PATTERN_LENGTH)

    def test_program_of_exactly_the_size_limit_builds(self):
        expected = []
        for loop in range(self.LOOPS):
            head = 5 * loop + 1
            expected += [
                loop_init(loop),
                loop_check(loop, 0, None, True, head + 1, head + 4),
                loop_iter(loop),
                char("a"),
                jmp(head),
            ]
        expected += [char("a")] * 4 + [MATCH]
        self.assertEqual(len(expected), limits.MAX_PROGRAM_SIZE)
        self.assert_listing(self.at_limit_pattern(), expected)

    def test_program_one_over_the_size_limit_is_too_large(self):
        parsed = parse(self.at_limit_pattern() + "a")
        with self.assertRaises(TooLarge) as caught:
            build_program(parsed)
        err = caught.exception
        self.assertEqual(err.kind, "too_large")
        self.assertEqual(err.limit, limits.LIMIT_NAMES["MAX_PROGRAM_SIZE"])
        # Same wording as every TooLarge: the value reached, then the limit. The value
        # is the first size over the limit, as with nesting depth in the parser.
        self.assertEqual(err.message, "program size is 20,001, the limit is 20,000")

    def test_too_large_program_position_is_none_or_inside_the_pattern(self):
        # render_error requires a position between 0 and the pattern length.
        pattern = self.at_limit_pattern() + "a"
        with self.assertRaises(TooLarge) as caught:
            compile_pattern(pattern)
        position = caught.exception.position
        if position is not None:
            self.assertGreaterEqual(position, 0)
            self.assertLessEqual(position, len(pattern))


class NestingLimitTests(ProgramTestCase):
    """Patterns at the parser's nesting depth limit compile without exhausting the
    interpreter stack (docs/05-architecture.md section 4.3: compilation is iterative)."""

    def test_two_hundred_nested_capturing_groups_compile_to_nested_saves(self):
        depth = limits.MAX_NESTING_DEPTH
        pattern = "(" * depth + "a" + ")" * depth
        # Group k opens k-th from the left, so starts go 0, 2, ..., 398 inward and ends
        # come back out 399, 397, ..., 1.
        expected = (
            [save(2 * k - 2) for k in range(1, depth + 1)]
            + [char("a")]
            + [save(2 * k - 1) for k in range(depth, 0, -1)]
            + [MATCH]
        )
        self.assertEqual(len(expected), 402)
        self.assert_listing(pattern, expected)

    def test_two_hundred_nested_capturing_groups_count_as_two_hundred_groups(self):
        depth = limits.MAX_NESTING_DEPTH
        program = compile_pattern("(" * depth + "a" + ")" * depth)
        self.assertEqual(program.group_count, depth)

    def test_deep_pattern_of_depth_two_has_the_layered_listing(self):
        # The depth-200 tests below rely on this per-level layout.
        self.assert_listing(
            deepest_pattern(2),  # (?:x|y(?:x|ya)*b)*b
            [
                loop_init(0),  # 0
                loop_check(0, 0, None, True, 2, 18),  # 1
                loop_iter(0),  # 2
                split(4, 6),  # 3
                char("x"),  # 4
                jmp(17),  # 5
                char("y"),  # 6
                loop_init(1),  # 7
                loop_check(1, 0, None, True, 9, 16),  # 8
                loop_iter(1),  # 9
                split(11, 13),  # 10
                char("x"),  # 11
                jmp(15),  # 12
                char("y"),  # 13
                char("a"),  # 14
                jmp(8),  # 15
                char("b"),  # 16: inner loop exit
                jmp(1),  # 17: end of the outer alternation
                char("b"),  # 18: outer loop exit
                MATCH,  # 19
            ],
        )

    def test_deepest_tree_at_the_nesting_limit_compiles_to_expected_length(self):
        # Each level is 9 instructions: LOOP_INIT, LOOP_CHECK, LOOP_ITER, SPLIT,
        # CHAR x, JMP, CHAR y, the back JMP, CHAR b. Plus CHAR a and MATCH:
        # 9 * 200 + 2 = 1,802.
        depth = limits.MAX_NESTING_DEPTH
        program = compile_pattern(deepest_pattern(depth))
        self.assertEqual(len(program.instructions), 9 * depth + 2)

    def test_compiling_the_deepest_tree_needs_no_stack_frame_per_level(self):
        # At the default recursion limit of 1,000 a recursive compiler with one frame
        # per tree node (4 per level here, 800 in all) still fits, so the tests above
        # cannot tell it from an iterative one. With only 100 frames to spare, any
        # compiler that spends even one frame per level of the 200 fails.
        depth = limits.MAX_NESTING_DEPTH
        parsed = parse(deepest_pattern(depth))
        default_limit = sys.getrecursionlimit()
        sys.setrecursionlimit(frames_in_use() + 100)
        try:
            program = build_program(parsed)
        finally:
            sys.setrecursionlimit(default_limit)
        self.assertEqual(len(program.instructions), 9 * depth + 2)

    def test_deepest_tree_at_the_nesting_limit_numbers_loops_outside_in(self):
        depth = limits.MAX_NESTING_DEPTH
        program = compile_pattern(deepest_pattern(depth))
        initialised = [
            instruction[1]
            for instruction in program.instructions
            if instruction[0] == "LOOP_INIT"
        ]
        self.assertEqual(initialised, list(range(depth)))
        self.assertEqual(program.loop_count, depth)



class WidenedBoundTests(unittest.TestCase):
    """docs/05-architecture.md section 5.2: a counted loop is written out while the
    copies stay within MAX_COUNTED_COPIES (64), otherwise widened if its body must
    consume. The bound is the loop's maximum, or its minimum plus one if unbounded."""

    def bound(self, pattern: str):
        return widened_bound(parse(pattern).tree)

    def test_no_counted_loop_or_small_ones(self) -> None:
        self.assertIsNone(self.bound("a+b*"))
        self.assertIsNone(self.bound("a{0,64}"))
        self.assertIsNone(self.bound("a{63,}"))

    def test_one_widened_loop(self) -> None:
        self.assertEqual(self.bound("a+a{0,1000}b"), 1000)
        self.assertEqual(self.bound("a{0,65}"), 65)
        # Unbounded: 64 + 1 copies are written for {64,}, one over the limit.
        self.assertEqual(self.bound("a{64,}"), 65)

    def test_largest_of_several(self) -> None:
        self.assertEqual(self.bound("a{0,100}b{0,300}c{2,5}"), 300)


if __name__ == "__main__":
    unittest.main()
