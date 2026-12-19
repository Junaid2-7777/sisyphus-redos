"""The parser on patterns it must accept: one test per row of docs/03-regex-dialect.md
sections 2 and 3, plus the edge shapes listed in docs/06-test-plan.md section 4.2.

Every expected tree is built by hand from the shape rules in ``sisyphus/syntax.py``.
Where a test asserts a single character or a literal run, the helper first checks the
expectation against CPython's ``re`` on the running interpreter, so a wrong hand-written
set fails against the oracle before it is compared with the parser.

Where a case says "re-verified", the meaning was checked with ``re.fullmatch`` on
CPython 3.10.22, 3.12.15 and 3.14.7.
"""

from __future__ import annotations

import re
import string
import unittest

from sisyphus.charset import CharSet, digit_class, space_class, word_class
from sisyphus.parser import parse
from sisyphus.syntax import (
    BOS,
    DOLLAR,
    EOS,
    LINE_END,
    LINE_START,
    NOT_WORD_BOUNDARY,
    WORD_BOUNDARY,
    Alt,
    Assert,
    Cat,
    Char,
    Empty,
    Group,
    Repeat,
)

_RE_FLAGS = {"a": re.ASCII, "m": re.MULTILINE, "s": re.DOTALL, "x": re.VERBOSE, "u": 0}

# Code points on which a hand-written set is compared with re: all of Latin-1 and Latin
# Extended-A, plus a few that separate the Unicode and ASCII classes (U+00A0 and U+3000
# are spaces, U+0660 is a digit, U+00E9 is a word character), a lone surrogate, and the
# ends of the code space.
PROBE_CODE_POINTS = tuple(range(0, 0x180)) + (
    0x0660,
    0x2014,
    0x2028,
    0x3000,
    0xD800,
    0xFFFF,
    0x1F600,
    0x10FFFF,
)

NOT_NEWLINE = CharSet.ANY.subtract(CharSet.of("\n"))


def re_flags(letters: str) -> int:
    value = 0
    for letter in letters:
        value |= _RE_FLAGS[letter]
    return value


def ch(chars: str) -> Char:
    """One position matching any of ``chars``."""
    return Char(CharSet.of(chars))


def cp(code_point: int) -> Char:
    return Char(CharSet.single(code_point))


def cat(*items) -> Cat:
    return Cat(tuple(items))


def alt(*options) -> Alt:
    return Alt(tuple(options))


def lit(text: str):
    """The tree for ``text`` matched literally, one ``Char`` per character."""
    if len(text) == 1:
        return ch(text)
    return cat(*(ch(c) for c in text))


def rep(body, low, high, greedy=True) -> Repeat:
    return Repeat(body, low, high, greedy)


def group(body, index=None, name=None) -> Group:
    return Group(body, index, name)


class ParserTestCase(unittest.TestCase):
    def assert_tree(self, pattern: str, expected, flags: str = "") -> None:
        self.assertEqual(parse(pattern, flags).tree, expected)

    def assert_char(self, pattern: str, expected: CharSet, flags: str = "") -> None:
        """``pattern`` is one character position matching exactly ``expected``."""
        compiled = re.compile(pattern, re_flags(flags))
        for code_point in PROBE_CODE_POINTS:
            self.assertEqual(
                compiled.fullmatch(chr(code_point)) is not None,
                expected.contains(code_point),
                "expected set disagrees with re for %r on U+%04X"
                % (pattern, code_point),
            )
        self.assert_tree(pattern, Char(expected), flags)

    def assert_literal(self, pattern: str, text: str, flags: str = "") -> None:
        """``pattern`` is ``text`` spelled literally, one ``Char`` per character."""
        self.assertIsNotNone(re.fullmatch(pattern, text, re_flags(flags)))
        self.assert_tree(pattern, lit(text), flags)


class CharacterTests(ParserTestCase):
    """docs/03-regex-dialect.md section 2.1."""

    def test_ordinary_character_is_itself(self):
        self.assert_char("a", CharSet.single(ord("a")))

    def test_ordinary_characters_in_sequence_make_a_cat(self):
        self.assert_tree("abc", cat(ch("a"), ch("b"), ch("c")))

    def test_non_ascii_character_is_itself(self):
        self.assert_char("\u00e9", CharSet.single(0xE9))

    def test_astral_character_is_one_position(self):
        self.assert_char("\U0001f600", CharSet.single(0x1F600))

    def test_nul_character_is_accepted(self):
        self.assert_char("\x00", CharSet.single(0))

    def test_lone_surrogate_is_accepted(self):
        self.assert_char("\ud800", CharSet.single(0xD800))

    def test_dot_is_everything_but_newline(self):
        self.assert_char(".", NOT_NEWLINE)

    def test_dot_under_flag_s_is_everything(self):
        self.assert_char(".", CharSet.ANY, flags="s")

    def test_escaped_ascii_punctuation_is_literal(self):
        for symbol in string.punctuation + " ":
            with self.subTest(symbol=symbol):
                self.assert_char("\\" + symbol, CharSet.single(ord(symbol)))

    def test_escaped_non_ascii_letter_is_literal(self):
        # re-verified: \é fullmatches "é". Only ASCII letters are reserved escapes.
        self.assert_char("\\\u00e9", CharSet.single(0xE9))

    def test_control_escapes(self):
        cases = {"a": 7, "f": 12, "n": 10, "r": 13, "t": 9, "v": 11}
        for letter, code_point in cases.items():
            with self.subTest(escape=letter):
                self.assert_char("\\" + letter, CharSet.single(code_point))

    def test_escaped_backslash(self):
        self.assert_char("\\\\", CharSet.single(0x5C))

    def test_hex_escape_takes_two_digits(self):
        self.assert_char("\\x41", CharSet.single(0x41))

    def test_hex_escape_third_digit_is_a_literal(self):
        self.assert_literal("\\x414", "A4")

    def test_four_digit_unicode_escape(self):
        self.assert_char("\\u00e9", CharSet.single(0xE9))

    def test_eight_digit_unicode_escape(self):
        self.assert_char("\\U0001F600", CharSet.single(0x1F600))

    def test_eight_digit_unicode_escape_at_the_top_of_the_code_space(self):
        self.assert_char("\\U0010FFFF", CharSet.single(0x10FFFF))

    def test_named_character_escape(self):
        self.assert_char("\\N{LATIN SMALL LETTER A}", CharSet.single(ord("a")))

    def test_named_character_escape_outside_ascii(self):
        self.assert_char("\\N{EM DASH}", CharSet.single(0x2014))

    def test_octal_zero_alone(self):
        self.assert_char("\\0", CharSet.single(0))

    def test_octal_zero_and_one_digit(self):
        self.assert_char("\\07", CharSet.single(7))

    def test_octal_zero_and_two_digits(self):
        self.assert_char("\\012", CharSet.single(10))

    def test_octal_zero_stops_after_two_more_digits(self):
        # re-verified: \0123 fullmatches "\n3".
        self.assert_literal("\\0123", "\n3")

    def test_octal_zero_stops_at_a_non_octal_digit(self):
        # re-verified: \08 fullmatches "\x008".
        self.assert_literal("\\08", "\x008")

    def test_three_digit_octal_escape(self):
        self.assert_char("\\101", CharSet.single(0x41))

    def test_largest_three_digit_octal_escape(self):
        self.assert_char("\\377", CharSet.single(0xFF))

    def test_digit_class_is_unicode_by_default(self):
        self.assert_char("\\d", digit_class(False))

    def test_digit_class_under_flag_a_is_ascii(self):
        self.assert_char("\\d", digit_class(True), flags="a")

    def test_space_class_is_unicode_by_default(self):
        self.assert_char("\\s", space_class(False))

    def test_space_class_under_flag_a_is_ascii(self):
        self.assert_char("\\s", space_class(True), flags="a")

    def test_word_class_is_unicode_by_default(self):
        self.assert_char("\\w", word_class(False))

    def test_word_class_under_flag_a_is_ascii(self):
        self.assert_char("\\w", word_class(True), flags="a")

    def test_negated_digit_class(self):
        self.assert_char("\\D", digit_class(False).negate())

    def test_negated_space_class(self):
        self.assert_char("\\S", space_class(False).negate())

    def test_negated_word_class(self):
        self.assert_char("\\W", word_class(False).negate())

    def test_negated_word_class_under_flag_a(self):
        self.assert_char("\\W", word_class(True).negate(), flags="a")


class CharacterClassTests(ParserTestCase):
    """docs/03-regex-dialect.md section 2.2."""

    def test_listed_characters(self):
        self.assert_char("[abc]", CharSet.of("abc"))

    def test_inclusive_range(self):
        self.assert_char("[a-z]", CharSet.range(ord("a"), ord("z")))

    def test_ranges_and_singles_combine(self):
        self.assert_char(
            "[a-z0-9_]",
            CharSet.range(ord("a"), ord("z"))
            .union(CharSet.range(ord("0"), ord("9")))
            .union(CharSet.of("_")),
        )

    def test_one_character_range(self):
        self.assert_char("[a-a]", CharSet.of("a"))

    def test_negated_class(self):
        self.assert_char("[^abc]", CharSet.of("abc").negate())

    def test_negated_range(self):
        self.assert_char("[^a-z]", CharSet.range(ord("a"), ord("z")).negate())

    def test_close_bracket_first_is_literal(self):
        self.assert_char("[]a]", CharSet.of("]a"))

    def test_close_bracket_alone_is_literal(self):
        self.assert_char("[]]", CharSet.of("]"))

    def test_close_bracket_after_caret_is_literal(self):
        self.assert_char("[^]a]", CharSet.of("]a").negate())

    def test_escaped_hyphen_is_literal(self):
        # re-verified: [a\-z] matches "-" but not "b".
        self.assert_char("[a\\-z]", CharSet.of("a-z"))

    def test_leading_hyphen_is_literal(self):
        self.assert_char("[-a]", CharSet.of("-a"))

    def test_trailing_hyphen_is_literal(self):
        self.assert_char("[a-]", CharSet.of("a-"))

    def test_hyphen_after_class_escape_is_literal(self):
        # re-verified: [\w-] compiles and matches "-".
        self.assert_char("[\\w-]", word_class(False).union(CharSet.of("-")))

    def test_hyphen_as_range_start(self):
        # re-verified: [--a] is the range U+002D..U+0061, so it matches "0".
        self.assert_char("[--a]", CharSet.range(ord("-"), ord("a")))

    def test_caret_not_first_is_literal(self):
        self.assert_char("[a^]", CharSet.of("a^"))

    def test_special_characters_are_literal_inside_a_class(self):
        self.assert_char("[.*+?(){}|$]", CharSet.of(".*+?(){}|$"))

    def test_class_escapes_inside_a_class(self):
        self.assert_char(
            "[\\d\\s\\w]",
            digit_class(False).union(space_class(False)).union(word_class(False)),
        )

    def test_negated_class_escapes_inside_a_class(self):
        self.assert_char(
            "[\\D\\S\\W]",
            digit_class(False)
            .negate()
            .union(space_class(False).negate())
            .union(word_class(False).negate()),
        )

    def test_class_escape_inside_a_class_under_flag_a(self):
        self.assert_char("[\\d]", digit_class(True), flags="a")

    def test_class_escape_inside_a_negated_class(self):
        self.assert_char("[^\\d]", digit_class(False).negate())

    def test_backslash_b_inside_a_class_is_backspace(self):
        self.assert_char("[\\b]", CharSet.single(8))

    def test_control_escapes_inside_a_class(self):
        self.assert_char("[\\a\\f\\n\\r\\t\\v\\\\]", CharSet.of("\a\f\n\r\t\v\\"))

    def test_hex_escape_inside_a_class(self):
        self.assert_char("[\\x41]", CharSet.single(0x41))

    def test_range_between_hex_escapes(self):
        self.assert_char("[\\x41-\\x43]", CharSet.range(0x41, 0x43))

    def test_range_between_control_escapes(self):
        self.assert_char("[\\n-\\r]", CharSet.range(10, 13))

    def test_unicode_escapes_inside_a_class(self):
        self.assert_char("[\\u00e9\\U0001F600]", CharSet.of("\u00e9\U0001f600"))

    def test_named_escape_inside_a_class(self):
        self.assert_char("[\\N{EM DASH}]", CharSet.single(0x2014))

    def test_whole_code_space_range(self):
        self.assert_char("[\\x00-\\U0010FFFF]", CharSet.ANY)

    def test_octal_escape_inside_a_class(self):
        self.assert_char("[\\101]", CharSet.single(0x41))

    def test_single_digit_inside_a_class_is_octal_not_a_backreference(self):
        # re-verified: [\1] fullmatches "\x01".
        self.assert_char("[\\1]", CharSet.single(1))

    def test_octal_zero_inside_a_class_stops_at_a_non_octal_digit(self):
        # re-verified: [\08] matches "\x00" and "8".
        self.assert_char("[\\08]", CharSet.of("\x008"))

    def test_escaped_punctuation_inside_a_class(self):
        self.assert_char("[\\]\\[\\^]", CharSet.of("][^"))


class GroupTests(ParserTestCase):
    """docs/03-regex-dialect.md section 2.3, groups."""

    def test_capturing_group(self):
        parsed = parse("(a)")
        self.assertEqual(parsed.tree, group(ch("a"), 1))
        self.assertEqual(parsed.group_count, 1)
        self.assertEqual(parsed.group_names, ())

    def test_non_capturing_group(self):
        parsed = parse("(?:a)")
        self.assertEqual(parsed.tree, group(ch("a")))
        self.assertEqual(parsed.group_count, 0)

    def test_named_group(self):
        parsed = parse("(?P<word>a)")
        self.assertEqual(parsed.tree, group(ch("a"), 1, "word"))
        self.assertEqual(parsed.group_count, 1)
        self.assertEqual(parsed.group_names, (("word", 1),))

    def test_groups_are_numbered_by_opening_paren(self):
        # re.compile("((a)(?:b)(?P<n>c))(d)").groups == 4 and groupindex == {"n": 3}.
        parsed = parse("((a)(?:b)(?P<n>c))(d)")
        self.assertEqual(
            parsed.tree,
            cat(
                group(
                    cat(group(ch("a"), 2), group(ch("b")), group(ch("c"), 3, "n")),
                    1,
                ),
                group(ch("d"), 4),
            ),
        )
        self.assertEqual(parsed.group_count, 4)
        self.assertEqual(parsed.group_names, (("n", 3),))

    def test_group_names_are_listed_in_index_order(self):
        parsed = parse("(?P<b>x)(?P<a>y)")
        self.assertEqual(parsed.group_names, (("b", 1), ("a", 2)))

    def test_empty_capturing_group(self):
        self.assert_tree("()", group(Empty(), 1))

    def test_empty_non_capturing_group(self):
        self.assert_tree("(?:)", group(Empty()))

    def test_group_body_is_a_sequence(self):
        self.assert_tree("(ab)", group(cat(ch("a"), ch("b")), 1))

    def test_comment_produces_no_node(self):
        self.assert_tree("a(?#comment)b", cat(ch("a"), ch("b")))

    def test_comment_alone_is_the_empty_pattern(self):
        self.assert_tree("(?#comment)", Empty())

    def test_comment_ends_at_the_first_close_paren(self):
        # re-verified: (?#a(b)c fullmatches "c".
        self.assert_tree("(?#a(b)c", ch("c"))

    def test_escaped_close_paren_does_not_end_a_comment(self):
        # re reads a comment escape by escape. re-verified on 3.10, 3.12 and 3.14:
        # (?#a\)b)c fullmatches "c".
        self.assert_tree("(?#a\\)b)c", ch("c"))

    def test_quantifier_after_comment_applies_to_the_atom_before_it(self):
        # re-verified: a(?#x)* fullmatches "" and "aaa".
        self.assert_tree("a(?#x)*", rep(ch("a"), 0, None))


class AlternationTests(ParserTestCase):
    """docs/03-regex-dialect.md section 2.3, alternation."""

    def test_two_alternatives(self):
        # CPython merges one-character branches into one set: re._parser.parse("a|b")
        # is [(IN, [(LITERAL, 97), (LITERAL, 98)])]. tests/test_parser_branches.py
        # covers the rewrite; this checks the plain case.
        self.assert_tree("a|b", ch("ab"))

    def test_alternatives_stay_flat_and_in_written_order(self):
        # CPython keeps these: re._parser.parse("cx|ay|bz") is one BRANCH of three
        # branches in written order.
        self.assert_tree(
            "cx|ay|bz", alt(lit("cx"), lit("ay"), lit("bz"))
        )

    def test_alternation_binds_looser_than_sequence(self):
        self.assert_tree("ab|cd", alt(cat(ch("a"), ch("b")), cat(ch("c"), ch("d"))))

    def test_alternation_inside_a_group(self):
        # re._parser.parse("(a|b)c") is
        # [(SUBPATTERN, (1, 0, 0, [(IN, [(LITERAL, 97), (LITERAL, 98)])])), (LITERAL, 99)].
        self.assert_tree("(a|b)c", cat(group(ch("ab"), 1), ch("c")))

    def test_empty_last_alternative(self):
        self.assert_tree("a|", alt(ch("a"), Empty()))

    def test_empty_first_alternative(self):
        self.assert_tree("|a", alt(Empty(), ch("a")))

    def test_empty_middle_alternative(self):
        self.assert_tree("a||b", alt(ch("a"), Empty(), ch("b")))

    def test_bar_alone_is_two_empty_alternatives(self):
        self.assert_tree("|", alt(Empty(), Empty()))

    def test_empty_alternative_inside_a_group(self):
        self.assert_tree("(a|)", group(alt(ch("a"), Empty()), 1))

    def test_group_of_two_empty_alternatives(self):
        self.assert_tree("(|)", group(alt(Empty(), Empty()), 1))


class QuantifierTests(ParserTestCase):
    """docs/03-regex-dialect.md section 2.4."""

    def test_every_quantifier_form(self):
        cases = [
            ("a*", 0, None, True),
            ("a*?", 0, None, False),
            ("a+", 1, None, True),
            ("a+?", 1, None, False),
            ("a?", 0, 1, True),
            ("a??", 0, 1, False),
            ("a{3}", 3, 3, True),
            ("a{3}?", 3, 3, False),
            ("a{2,}", 2, None, True),
            ("a{2,}?", 2, None, False),
            ("a{,4}", 0, 4, True),
            ("a{,4}?", 0, 4, False),
            ("a{2,4}", 2, 4, True),
            ("a{2,4}?", 2, 4, False),
            ("a{0}", 0, 0, True),
            ("a{0,0}", 0, 0, True),
        ]
        for pattern, low, high, greedy in cases:
            with self.subTest(pattern=pattern):
                self.assert_tree(pattern, rep(ch("a"), low, high, greedy))

    def test_comma_alone_in_braces_is_zero_or_more(self):
        # Dialect section 5.4 defers to re. re-verified: a{,} fullmatches "" and "aaa"
        # but not "a{,}", so it is a quantifier and not a literal.
        self.assert_tree("a{,}", rep(ch("a"), 0, None))

    def test_different_spellings_give_equal_trees(self):
        self.assertEqual(parse("a{0,}").tree, parse("a*").tree)
        self.assertEqual(parse("a{1,}").tree, parse("a+").tree)
        self.assertEqual(parse("a{0,1}").tree, parse("a?").tree)

    def test_quantifier_applies_to_the_last_atom_only(self):
        self.assert_tree("ab*", cat(ch("a"), rep(ch("b"), 0, None)))

    def test_quantifier_on_a_group(self):
        self.assert_tree("(ab)+", rep(group(cat(ch("a"), ch("b")), 1), 1, None))

    def test_quantifier_on_a_class(self):
        self.assert_tree("[ab]?", rep(ch("ab"), 0, 1))

    def test_quantifier_on_an_escape(self):
        self.assert_tree("\\N{EM DASH}*", rep(cp(0x2014), 0, None))

    def test_quantifier_on_an_empty_group(self):
        self.assert_tree("()*", rep(group(Empty(), 1), 0, None))

    def test_largest_count_re_accepts(self):
        # On 3.10, 3.12 and 3.14, a{4294967294} compiles and a{4294967295} raises
        # OverflowError: the bound is MAXREPEAT - 1 = 2**32 - 2.
        self.assert_tree("a{4294967294}", rep(ch("a"), 4294967294, 4294967294))


class LiteralBraceTests(ParserTestCase):
    """A ``{`` that does not begin a well-formed quantifier is a literal, and what
    follows it is parsed normally. Each shape was checked with ``re.fullmatch``, and
    ``assert_literal`` checks it again on the running interpreter."""

    def test_brace_at_end(self):
        self.assert_literal("a{", "a{")

    def test_empty_braces(self):
        self.assert_literal("a{}", "a{}")

    def test_letter_in_braces(self):
        self.assert_literal("a{x}", "a{x}")

    def test_unclosed_range(self):
        self.assert_literal("a{1,2", "a{1,2")

    def test_unclosed_count(self):
        self.assert_literal("a{1", "a{1")

    def test_unclosed_count_with_comma(self):
        self.assert_literal("a{1,", "a{1,")

    def test_empty_braces_alone(self):
        self.assert_literal("{}", "{}")

    def test_open_brace_alone(self):
        self.assert_literal("{", "{")

    def test_space_before_count(self):
        self.assert_literal("a{ 1}", "a{ 1}")

    def test_space_after_count(self):
        self.assert_literal("a{1 }", "a{1 }")

    def test_negative_count(self):
        self.assert_literal("x{-1}", "x{-1}")

    def test_three_numbers(self):
        self.assert_literal("a{1,2,3}", "a{1,2,3}")

    def test_quantifier_after_literal_brace_applies_to_the_close_brace(self):
        # re-verified: a{x}* fullmatches "a{x" and "a{x}}}".
        self.assert_tree(
            "a{x}*", cat(ch("a"), ch("{"), ch("x"), rep(ch("}"), 0, None))
        )

    def test_quantifier_inside_an_unclosed_brace_is_a_real_quantifier(self):
        # re-verified: a{1,2* fullmatches "a{1," and "a{1,222".
        self.assert_tree(
            "a{1,2*",
            cat(ch("a"), ch("{"), ch("1"), ch(","), rep(ch("2"), 0, None)),
        )


class AnchorTests(ParserTestCase):
    """docs/03-regex-dialect.md sections 2.5 and 3."""

    def test_caret_is_start_of_string(self):
        self.assert_tree("^", Assert(BOS))

    def test_caret_under_flag_m_is_line_start(self):
        self.assert_tree("^", Assert(LINE_START), flags="m")

    def test_dollar_is_end_or_before_final_newline(self):
        self.assert_tree("$", Assert(DOLLAR))

    def test_dollar_under_flag_m_is_line_end(self):
        self.assert_tree("$", Assert(LINE_END), flags="m")

    def test_backslash_capital_a_is_start_of_string(self):
        self.assert_tree("\\A", Assert(BOS))

    def test_backslash_capital_z_is_end_of_string(self):
        self.assert_tree("\\Z", Assert(EOS))

    def test_backslash_capital_a_ignores_flag_m(self):
        self.assert_tree("\\A", Assert(BOS), flags="m")

    def test_backslash_capital_z_ignores_flag_m(self):
        self.assert_tree("\\Z", Assert(EOS), flags="m")

    def test_word_boundary(self):
        self.assert_tree("\\b", Assert(WORD_BOUNDARY))

    def test_not_word_boundary(self):
        self.assert_tree("\\B", Assert(NOT_WORD_BOUNDARY))

    def test_caret_in_the_middle_is_an_assertion(self):
        self.assert_tree("a^b", cat(ch("a"), Assert(BOS), ch("b")))

    def test_anchored_pattern(self):
        self.assert_tree("^a$", cat(Assert(BOS), ch("a"), Assert(DOLLAR)))

    def test_word_boundaries_around_a_word(self):
        self.assert_tree(
            "\\bab\\b",
            cat(Assert(WORD_BOUNDARY), ch("a"), ch("b"), Assert(WORD_BOUNDARY)),
        )


class FlagTests(ParserTestCase):
    """docs/03-regex-dialect.md section 2.6: flags from the argument and from leading
    flag groups, and the ``flags`` field of the result."""

    def test_no_flags(self):
        self.assertEqual(parse("a").flags, "")

    def test_flags_argument_is_reported_sorted(self):
        self.assertEqual(parse("a", "sm").flags, "ms")

    def test_every_supported_flag_letter(self):
        self.assertEqual(parse("a", "xsma").flags, "amsx")

    def test_flag_u_is_accepted_and_dropped(self):
        self.assertEqual(parse("a", "u").flags, "")

    def test_leading_flag_group_sets_flags(self):
        parsed = parse("(?s).")
        self.assertEqual(parsed.tree, Char(CharSet.ANY))
        self.assertEqual(parsed.flags, "s")

    def test_leading_flag_group_with_several_letters(self):
        parsed = parse("(?ms)^$")
        self.assertEqual(parsed.tree, cat(Assert(LINE_START), Assert(LINE_END)))
        self.assertEqual(parsed.flags, "ms")

    def test_inline_u_is_dropped(self):
        parsed = parse("(?u)a")
        self.assertEqual(parsed.tree, ch("a"))
        self.assertEqual(parsed.flags, "")

    def test_several_leading_flag_groups_combine(self):
        # re-verified: (?s)(?m)a compiles on 3.10, 3.12 and 3.14 with no warning.
        parsed = parse("(?s)(?m)a")
        self.assertEqual(parsed.tree, ch("a"))
        self.assertEqual(parsed.flags, "ms")

    def test_comment_before_flag_group_still_counts_as_the_start(self):
        # re-verified: (?#c)(?s)a compiles on 3.10, 3.12 and 3.14 with no warning.
        parsed = parse("(?#c)(?s).")
        self.assertEqual(parsed.tree, Char(CharSet.ANY))
        self.assertEqual(parsed.flags, "s")

    def test_inline_and_argument_flags_combine(self):
        self.assertEqual(parse("(?s)a", "x").flags, "sx")

    def test_inline_a_changes_class_escapes(self):
        parsed = parse("(?a)\\w")
        self.assertEqual(parsed.tree, Char(word_class(True)))
        self.assertEqual(parsed.flags, "a")

    def test_inline_m_changes_anchors(self):
        self.assert_tree("(?m)^a$", cat(Assert(LINE_START), ch("a"), Assert(LINE_END)))

    def test_flag_group_alone_is_the_empty_pattern(self):
        parsed = parse("(?x)")
        self.assertEqual(parsed.tree, Empty())
        self.assertEqual(parsed.flags, "x")


class VerboseFlagTests(ParserTestCase):
    """Flag ``x``: whitespace and ``#`` comments are skipped outside classes."""

    def test_whitespace_is_ignored(self):
        self.assert_tree("a b", cat(ch("a"), ch("b")), flags="x")

    def test_whitespace_is_literal_without_flag_x(self):
        self.assert_literal("a b", "a b")

    def test_every_python_whitespace_character_is_ignored(self):
        # re-verified: " \t\n\r\v\f" + "a" under re.X fullmatches "a".
        self.assert_tree(" \t\n\r\x0b\x0ca", ch("a"), flags="x")

    def test_comment_runs_to_end_of_line(self):
        self.assert_tree("a # comment\nb", cat(ch("a"), ch("b")), flags="x")

    def test_comment_runs_to_end_of_pattern(self):
        self.assert_tree("a#b", ch("a"), flags="x")

    def test_special_characters_inside_a_comment_are_ignored(self):
        self.assert_tree("a#([\nb", cat(ch("a"), ch("b")), flags="x")

    def test_escaped_newline_does_not_end_a_comment(self):
        # re reads a comment escape by escape, so backslash-newline is one token and
        # the comment runs on to the next bare newline. re-verified on 3.10, 3.12 and
        # 3.14: "a#x\\\nb\nc" under re.X fullmatches "ac".
        self.assert_tree("a#x\\\nb\nc", cat(ch("a"), ch("c")), flags="x")

    def test_escaped_space_is_literal(self):
        self.assert_tree("a\\ b", cat(ch("a"), ch(" "), ch("b")), flags="x")

    def test_escaped_hash_is_literal(self):
        self.assert_tree("a\\#b", cat(ch("a"), ch("#"), ch("b")), flags="x")

    def test_whitespace_inside_a_class_is_literal(self):
        self.assert_char("[a b]", CharSet.of("a b"), flags="x")

    def test_hash_inside_a_class_is_literal(self):
        self.assert_char("[#]", CharSet.of("#"), flags="x")

    def test_whitespace_between_atom_and_quantifier_is_ignored(self):
        # re-verified: "a *" under re.X fullmatches "aaa".
        self.assert_tree("a *", rep(ch("a"), 0, None), flags="x")

    def test_whitespace_inside_braces_makes_them_literal(self):
        # re-verified: (?x)a{1, 2} fullmatches "a{1,2}": the space ends the quantifier
        # shape, then the spaces are skipped as usual.
        self.assert_tree(
            "(?x)a{1, 2}",
            cat(ch("a"), ch("{"), ch("1"), ch(","), ch("2"), ch("}")),
        )

    def test_only_whitespace_is_the_empty_pattern(self):
        self.assert_tree("   ", Empty(), flags="x")

    def test_inline_x_enables_verbose_mode(self):
        self.assert_tree("(?x) a b ", cat(ch("a"), ch("b")))


class EmptyAndWhitespacePatternTests(ParserTestCase):
    """docs/03-regex-dialect.md section 5.2, the inputs that are valid."""

    def test_empty_pattern(self):
        parsed = parse("")
        self.assertEqual(parsed.tree, Empty())
        self.assertEqual(parsed.flags, "")
        self.assertEqual(parsed.group_count, 0)
        self.assertEqual(parsed.group_names, ())

    def test_single_space_is_a_literal(self):
        self.assert_char(" ", CharSet.of(" "))

    def test_spaces_are_literals(self):
        self.assert_literal("  ", "  ")


class NodePositionTests(ParserTestCase):
    """``start`` and ``end`` are offsets into the pattern text, end exclusive."""

    def assert_span(self, node, start: int, end: int) -> None:
        self.assertEqual((node.start, node.end), (start, end))

    def test_char_span(self):
        self.assert_span(parse("ab").tree.items[1], 1, 2)

    def test_escape_span_covers_the_whole_escape(self):
        self.assert_span(parse("\\x41").tree, 0, 4)

    def test_class_span_covers_both_brackets(self):
        self.assert_span(parse("a[bc]").tree.items[1], 1, 5)

    def test_group_span_covers_both_parens(self):
        self.assert_span(parse("x(ab)").tree.items[1], 1, 5)

    def test_repeat_span_covers_body_and_quantifier(self):
        self.assert_span(parse("a{2,3}?").tree, 0, 7)

    def test_assert_span(self):
        self.assert_span(parse("a\\b").tree.items[1], 1, 3)


if __name__ == "__main__":
    unittest.main()
