"""The parser on patterns it must reject: one test per row of docs/03-regex-dialect.md
sections 4 and 5.1, plus the ordering, caret-position and size-limit cases from
docs/06-test-plan.md sections 4.2 and 5.

Every syntax message and position below was read from ``re.error.msg`` and
``re.error.pos`` on CPython 3.10.22, 3.12.15 and 3.14.7. Unless a comment says
otherwise, all three agree. Where they differ, the expected value is the one Sisyphus
gives on every version (the version rules are in the dialect file, section 6).

Every pattern rejected as unsupported was checked to compile under ``re.compile`` on
3.12 and 3.14, so the rejection is about the dialect and not about syntax.
"""

from __future__ import annotations

import unittest
from typing import Optional, Tuple

from sisyphus.errors import RegexSyntaxError, TooLarge, UnsupportedFeature
from sisyphus.parser import parse

# docs/02-product-spec.md section 9.
PATTERN_LENGTH_LIMIT = 10_000
NESTING_DEPTH_LIMIT = 200


def nested_groups(depth: int, opener: str = "(") -> str:
    return opener * depth + "a" + ")" * depth


class RejectTestCase(unittest.TestCase):
    def assert_syntax(
        self, pattern: str, message: str, position, flags: str = ""
    ) -> None:
        with self.assertRaises(RegexSyntaxError) as caught:
            parse(pattern, flags)
        err = caught.exception
        self.assertEqual(
            (err.kind, err.message, err.position), ("syntax", message, position)
        )

    def assert_unsupported(
        self, pattern: str, feature: str, position, flags: str = ""
    ) -> None:
        with self.assertRaises(UnsupportedFeature) as caught:
            parse(pattern, flags)
        err = caught.exception
        self.assertEqual(
            (err.kind, err.feature, err.message, err.position),
            ("unsupported", feature, feature, position),
        )

    def assert_too_large(self, pattern: str, limit: str) -> TooLarge:
        with self.assertRaises(TooLarge) as caught:
            parse(pattern)
        err = caught.exception
        self.assertEqual((err.kind, err.limit), ("too_large", limit))
        return err


class UnsupportedFeatureTests(RejectTestCase):
    """docs/03-regex-dialect.md section 4. The position is the first character of the
    construct: the backslash, the opening paren, or the quantifier's first character."""

    def test_numbered_backreference(self):
        self.assert_unsupported("(a)\\1", "backreference", 3)

    def test_two_digit_backreference(self):
        # With ten groups, \10 is a backreference and not an octal escape.
        self.assert_unsupported("(a)(b)(c)(d)(e)(f)(g)(h)(i)(j)\\10", "backreference", 30)

    def test_named_backreference(self):
        self.assert_unsupported("(?P<n>a)(?P=n)", "backreference", 8)

    def test_positive_lookahead(self):
        self.assert_unsupported("(?=a)", "lookahead", 0)

    def test_negative_lookahead(self):
        self.assert_unsupported("a(?!b)", "lookahead", 1)

    def test_positive_lookbehind(self):
        self.assert_unsupported("(?<=a)b", "lookbehind", 0)

    def test_negative_lookbehind(self):
        self.assert_unsupported("a(?<!b)", "lookbehind", 1)

    def test_conditional_group_by_number(self):
        self.assert_unsupported("(a)(?(1)b|c)", "conditional group", 3)

    def test_conditional_group_by_name(self):
        self.assert_unsupported("(?P<n>a)(?(n)b|c)", "conditional group", 8)

    def test_possessive_star(self):
        # 3.10: re says "multiple repeat" at 2. Sisyphus: unsupported everywhere.
        self.assert_unsupported("a*+", "possessive quantifier", 1)

    def test_possessive_plus(self):
        self.assert_unsupported("a++", "possessive quantifier", 1)

    def test_possessive_question_mark(self):
        self.assert_unsupported("a?+", "possessive quantifier", 1)

    def test_possessive_counted_repeat(self):
        # 3.10: re says "multiple repeat" at 6.
        self.assert_unsupported("a{1,2}+", "possessive quantifier", 1)

    def test_possessive_exact_count(self):
        # 3.10: re says "multiple repeat" at 4.
        self.assert_unsupported("a{2}+", "possessive quantifier", 1)

    def test_possessive_quantifier_on_a_group(self):
        # 3.10: re says "multiple repeat" at 7.
        self.assert_unsupported("(?:ab)*+", "possessive quantifier", 6)

    def test_atomic_group(self):
        # 3.10: re says "unknown extension ?>" at 1.
        self.assert_unsupported("(?>a)", "atomic group", 0)

    def test_atomic_group_after_a_character(self):
        # 3.10: re says "unknown extension ?>" at 2.
        self.assert_unsupported("x(?>a)", "atomic group", 1)

    def test_inline_ignorecase(self):
        self.assert_unsupported("(?i)a", "IGNORECASE flag", 0)

    def test_inline_ignorecase_among_other_flags(self):
        self.assert_unsupported("(?si)a", "IGNORECASE flag", 0)

    def test_ignorecase_from_the_flags_argument_has_no_position(self):
        self.assert_unsupported("a", "IGNORECASE flag", None, flags="i")

    def test_ignorecase_among_other_flag_arguments(self):
        self.assert_unsupported("a", "IGNORECASE flag", None, flags="mi")

    def test_scoped_ignorecase(self):
        self.assert_unsupported("(?i:a)", "scoped flags", 0)

    def test_scoped_flag_turned_off(self):
        self.assert_unsupported("(?-i:a)", "scoped flags", 0)

    def test_scoped_flag_other_than_ignorecase(self):
        self.assert_unsupported("(?s:a)", "scoped flags", 0)

    def test_scoped_flags_on_and_off(self):
        self.assert_unsupported("x(?m-s:a)", "scoped flags", 1)

    def test_scoped_flags_several_off(self):
        self.assert_unsupported("(?-ims:a)", "scoped flags", 0)

    def test_backslash_z(self):
        # 3.14 compiles \z; 3.10 and 3.12 say "bad escape \z" at 0. Sisyphus: unsupported
        # on every version.
        self.assert_unsupported("\\z", "\\z escape", 0)

    def test_backslash_z_after_a_character(self):
        self.assert_unsupported("a\\z", "\\z escape", 1)


class FirstUnsupportedWinsTests(RejectTestCase):
    """With several unsupported constructs, the first in reading order is reported."""

    def test_lookahead_before_backreference(self):
        self.assert_unsupported("(a)(?=b)\\1", "lookahead", 3)

    def test_backreference_before_lookahead(self):
        self.assert_unsupported("(a)\\1(?=b)", "backreference", 3)

    def test_backslash_z_before_lookahead(self):
        self.assert_unsupported("\\z(?=a)", "\\z escape", 0)

    def test_ignorecase_before_lookahead(self):
        self.assert_unsupported("(?i)(?=a)", "IGNORECASE flag", 0)

    def test_possessive_before_lookahead(self):
        self.assert_unsupported("a*+(?=b)", "possessive quantifier", 1)

    def test_lookahead_nested_in_a_group(self):
        self.assert_unsupported("((?=a))", "lookahead", 1)


class SyntaxErrorTests(RejectTestCase):
    """docs/03-regex-dialect.md section 5.1, one test per trigger."""

    def test_unterminated_group(self):
        self.assert_syntax("(a", "missing ), unterminated subpattern", 0)

    def test_unbalanced_close_paren(self):
        self.assert_syntax("a)", "unbalanced parenthesis", 1)

    def test_unterminated_class(self):
        self.assert_syntax("[a", "unterminated character set", 0)

    def test_empty_class_is_unterminated(self):
        # The first ] is literal, so the class never closes.
        self.assert_syntax("[]", "unterminated character set", 0)

    def test_empty_negated_class_is_unterminated(self):
        self.assert_syntax("[^]", "unterminated character set", 0)

    def test_unterminated_class_ending_in_a_hyphen(self):
        self.assert_syntax("[a-", "unterminated character set", 0)

    def test_reversed_range(self):
        self.assert_syntax("[z-a]", "bad character range z-a", 1)

    def test_reversed_range_in_an_unterminated_class(self):
        # The range is checked as soon as it is read, before the class end.
        self.assert_syntax("[z-a", "bad character range z-a", 1)

    def test_range_from_a_class_escape(self):
        self.assert_syntax("[\\d-x]", "bad character range \\d-x", 1)

    def test_range_to_a_class_escape(self):
        self.assert_syntax("[a-\\d]", "bad character range a-\\d", 1)

    def test_range_ending_in_a_hyphen(self):
        # re also emits FutureWarning "Possible set difference" here, on every version.
        self.assert_syntax("[a--]", "bad character range a--", 1)

    def test_nothing_to_repeat_at_start(self):
        self.assert_syntax("*a", "nothing to repeat", 0)

    def test_nothing_to_repeat_after_bar(self):
        self.assert_syntax("a|*", "nothing to repeat", 2)

    def test_nothing_to_repeat_after_open_paren(self):
        self.assert_syntax("(*)", "nothing to repeat", 1)

    def test_caret_cannot_be_repeated(self):
        self.assert_syntax("^*", "nothing to repeat", 1)

    def test_dollar_cannot_be_repeated(self):
        self.assert_syntax("$*", "nothing to repeat", 1)

    def test_word_boundary_cannot_be_repeated(self):
        self.assert_syntax("\\b*", "nothing to repeat", 2)

    def test_counted_repeat_with_nothing_before_it(self):
        self.assert_syntax("{1}", "nothing to repeat", 0)

    def test_counted_repeat_after_bar(self):
        self.assert_syntax("a|{1}", "nothing to repeat", 2)

    def test_comment_is_not_something_to_repeat(self):
        self.assert_syntax("(?#x)*", "nothing to repeat", 5)

    def test_double_star(self):
        self.assert_syntax("a**", "multiple repeat", 2)

    def test_plus_then_star(self):
        self.assert_syntax("a+*", "multiple repeat", 2)

    def test_two_counted_repeats(self):
        self.assert_syntax("a{2}{3}", "multiple repeat", 4)

    def test_lazy_quantifier_then_plus(self):
        # Lazy then +, not a possessive form.
        self.assert_syntax("a*?+", "multiple repeat", 3)

    def test_lazy_counted_repeat_then_plus(self):
        self.assert_syntax("a{1,2}?+", "multiple repeat", 7)

    def test_min_greater_than_max(self):
        self.assert_syntax("a{3,1}", "min repeat greater than max repeat", 2)

    def test_repetition_number_too_large(self):
        # re raises OverflowError with no position; Sisyphus points at the {.
        self.assert_syntax("a{99999999999}", "the repetition number is too large", 1)

    def test_smallest_repetition_number_that_is_too_large(self):
        # 4294967295 is the first count re refuses (a{4294967294} compiles).
        self.assert_syntax("a{4294967295}", "the repetition number is too large", 1)

    def test_upper_repetition_number_too_large(self):
        self.assert_syntax("a{1,99999999999}", "the repetition number is too large", 1)

    def test_upper_only_repetition_number_too_large(self):
        self.assert_syntax("a{,99999999999}", "the repetition number is too large", 1)

    def test_repetition_number_too_large_beats_min_greater_than_max(self):
        self.assert_syntax("a{99999999999,1}", "the repetition number is too large", 1)

    def test_repetition_number_too_large_beats_a_later_error(self):
        self.assert_syntax("a{99999999999}(", "the repetition number is too large", 1)

    def test_repetition_number_too_large_points_at_its_own_brace(self):
        self.assert_syntax("ab{99999999999}", "the repetition number is too large", 2)

    def test_unknown_letter_escape(self):
        self.assert_syntax("\\q", "bad escape \\q", 0)

    def test_backslash_e_is_an_unknown_escape(self):
        self.assert_syntax("\\e", "bad escape \\e", 0)

    def test_unknown_letter_escape_inside_a_class(self):
        self.assert_syntax("[\\q]", "bad escape \\q", 1)

    def test_anchor_escapes_are_bad_inside_a_class(self):
        for letter in "ABZz":
            with self.subTest(letter=letter):
                self.assert_syntax("[\\%s]" % letter, "bad escape \\%s" % letter, 1)

    def test_digit_eight_inside_a_class_is_a_bad_escape(self):
        self.assert_syntax("[\\8]", "bad escape \\8", 1)

    def test_lone_backslash(self):
        self.assert_syntax("\\", "bad escape (end of pattern)", 0)

    def test_trailing_backslash(self):
        self.assert_syntax("a\\", "bad escape (end of pattern)", 1)

    def test_trailing_backslash_inside_a_class(self):
        self.assert_syntax("[a\\", "bad escape (end of pattern)", 2)

    def test_hex_escape_with_one_digit(self):
        self.assert_syntax("\\x1", "incomplete escape \\x1", 0)

    def test_hex_escape_with_no_hex_digits(self):
        # The dialect file lumps this with \x1; re's message names only the hex digits
        # it read, which here is none.
        self.assert_syntax("\\xzz", "incomplete escape \\x", 0)

    def test_short_unicode_escape(self):
        self.assert_syntax("\\u12", "incomplete escape \\u12", 0)

    def test_unicode_escape_above_the_code_space(self):
        self.assert_syntax("\\U00110000", "bad escape \\U00110000", 0)

    def test_unknown_character_name(self):
        self.assert_syntax(
            "\\N{NO SUCH NAME}", "undefined character name 'NO SUCH NAME'", 0
        )

    def test_named_escape_without_braces(self):
        self.assert_syntax("\\N", "missing {", 2)

    def test_named_escape_with_nothing_after_the_brace(self):
        # The dialect file says "missing }, unterminated name"; re says this.
        self.assert_syntax("\\N{", "missing character name", 3)

    def test_unterminated_character_name(self):
        self.assert_syntax("\\N{LATIN", "missing }, unterminated name", 3)

    def test_octal_escape_above_range(self):
        self.assert_syntax(
            "\\400", "octal escape value \\400 outside of range 0-0o377", 0
        )

    def test_largest_octal_escape_above_range(self):
        self.assert_syntax(
            "\\777", "octal escape value \\777 outside of range 0-0o377", 0
        )

    def test_octal_escape_above_range_inside_a_class(self):
        self.assert_syntax(
            "[\\400]", "octal escape value \\400 outside of range 0-0o377", 1
        )

    def test_backreference_to_a_missing_group(self):
        self.assert_syntax("\\1", "invalid group reference 1", 1)

    def test_backreference_past_the_last_group(self):
        self.assert_syntax("(a)\\2", "invalid group reference 2", 4)

    def test_two_digit_backreference_to_a_missing_group(self):
        self.assert_syntax("\\10", "invalid group reference 10", 1)

    def test_digit_eight_is_a_group_reference_not_octal(self):
        self.assert_syntax("\\8", "invalid group reference 8", 1)

    def test_backreference_to_an_open_group(self):
        self.assert_syntax("(a\\1)", "cannot refer to an open group", 2)

    def test_named_backreference_to_an_unknown_name(self):
        self.assert_syntax("(?P=n)", "unknown group name 'n'", 4)

    def test_named_backreference_to_an_open_group(self):
        self.assert_syntax("(?P<n>a(?P=n))", "cannot refer to an open group", 11)

    def test_conditional_on_a_missing_group(self):
        self.assert_syntax("(?(1)a|b)", "invalid group reference 1", 3)

    def test_conditional_on_an_unknown_name(self):
        self.assert_syntax("(?(a)b)", "unknown group name 'a'", 3)

    def test_variable_width_lookbehind(self):
        # re raises this from its compiler, not its parser, so re.error.pos is None.
        self.assert_syntax("(?<=a|bb)c", "look-behind requires fixed-width pattern", None)

    def test_question_mark_at_end(self):
        self.assert_syntax("(?", "unexpected end of pattern", 2)

    def test_unknown_extension(self):
        self.assert_syntax("(?Z)", "unknown extension ?Z", 1)

    def test_unknown_lowercase_letter_is_an_unknown_extension(self):
        # The dialect file lists (?z) under "unknown flag"; re says this, because z is
        # not a flag letter at all.
        self.assert_syntax("(?z)", "unknown extension ?z", 1)

    def test_t_is_an_unknown_extension(self):
        # 3.14 rejects (?t); 3.10 and 3.12 accept it as the old TEMPLATE flag.
        # Sisyphus: syntax error on every version, as 3.14.
        self.assert_syntax("(?t)a", "unknown extension ?t", 1)

    def test_unknown_p_extension(self):
        self.assert_syntax("(?Px)", "unknown extension ?Px", 1)

    def test_lookbehind_lookalike_is_an_unknown_extension(self):
        self.assert_syntax("(?<a", "unknown extension ?<a", 1)

    def test_empty_group_name(self):
        self.assert_syntax("(?P<>a)", "missing group name", 4)

    def test_group_name_starting_with_a_digit(self):
        self.assert_syntax("(?P<1a>a)", "bad character in group name '1a'", 4)

    def test_duplicate_group_name(self):
        self.assert_syntax(
            "(?P<n>a)(?P<n>b)",
            "redefinition of group name 'n' as group 2; was group 1",
            12,
        )

    def test_unterminated_group_name(self):
        self.assert_syntax("(?P<n", "missing >, unterminated name", 4)

    def test_unterminated_comment(self):
        self.assert_syntax("(?#abc", "missing ), unterminated comment", 0)

    def test_escaped_close_paren_does_not_end_a_comment(self):
        self.assert_syntax("(?#a\\)", "missing ), unterminated comment", 0)

    def test_trailing_backslash_inside_a_comment(self):
        self.assert_syntax("(?#\\", "bad escape (end of pattern)", 3)

    def test_global_flags_after_the_start(self):
        # 3.10 only warns (DeprecationWarning) and compiles. Sisyphus: syntax error on
        # every version, as 3.11 and later.
        self.assert_syntax("a(?s)b", "global flags not at the start of the expression", 1)

    def test_global_flags_after_a_flag_group_and_a_character(self):
        # 3.10 only warns.
        self.assert_syntax(
            "(?s)a(?m)", "global flags not at the start of the expression", 5
        )

    def test_unknown_flag_letter_after_a_known_one(self):
        self.assert_syntax("(?az)", "unknown flag", 3)

    def test_unknown_flag_letter_in_scoped_flags(self):
        self.assert_syntax("(?i-z:a)", "unknown flag", 4)

    def test_locale_flag_is_a_syntax_error_for_str_patterns(self):
        # The dialect file lists (?L) as unsupported; re rejects it on every version.
        self.assert_syntax(
            "(?L)", "bad inline flags: cannot use 'L' flag with a str pattern", 3
        )

    def test_unterminated_flag_group(self):
        self.assert_syntax("(?s", "missing -, : or )", 3)

    def test_flag_group_with_only_a_minus(self):
        self.assert_syntax("(?-)", "missing flag", 3)

    def test_turning_flags_off_needs_a_colon(self):
        self.assert_syntax("(?-i)", "missing :", 4)

    def test_flag_turned_on_and_off(self):
        self.assert_syntax("(?s-s:a)", "bad inline flags: flag turned on and off", 5)

    def test_inline_ascii_and_unicode_together(self):
        self.assert_syntax(
            "(?au)", "bad inline flags: flags 'a', 'u' and 'L' are incompatible", 4
        )

    def test_turning_off_ascii(self):
        self.assert_syntax(
            "(?a-u:b)", "bad inline flags: cannot turn off flags 'a', 'u' and 'L'", 5
        )

    def test_ascii_and_unicode_flag_groups_together(self):
        # re raises ValueError, not re.error, so there is no position.
        self.assert_syntax("(?a)(?u)a", "ASCII and UNICODE flags are incompatible", None)

    def test_unicode_flag_group_with_ascii_argument(self):
        # re.compile("(?u)a", re.ASCII) raises ValueError.
        self.assert_syntax(
            "(?u)a", "ASCII and UNICODE flags are incompatible", None, flags="a"
        )

    def test_ascii_flag_group_with_unicode_argument(self):
        # re.compile("(?a)a", re.UNICODE) raises ValueError.
        self.assert_syntax(
            "(?a)a", "ASCII and UNICODE flags are incompatible", None, flags="u"
        )

    def test_trailing_backslash_inside_a_verbose_comment(self):
        self.assert_syntax("a#\\", "bad escape (end of pattern)", 2, flags="x")

    def test_whitespace_splits_a_lazy_quantifier_under_flag_x(self):
        # "a* ?" under x is a* followed by a second quantifier, not a*?.
        self.assert_syntax("(?x)a* ?", "multiple repeat", 7)


class SyntaxBeatsUnsupportedTests(RejectTestCase):
    """If re rejects the pattern, the result is a syntax error even when an unsupported
    construct comes first."""

    def test_unterminated_group_after_backreference(self):
        self.assert_syntax("(a)\\1(", "missing ), unterminated subpattern", 5)

    def test_unterminated_class_after_lookahead(self):
        self.assert_syntax("(?=a)[", "unterminated character set", 5)

    def test_bad_escape_after_backreference(self):
        self.assert_syntax("(a)\\1\\q", "bad escape \\q", 5)

    def test_bad_escape_after_lookahead(self):
        self.assert_syntax("(?=a)\\q", "bad escape \\q", 5)

    def test_unterminated_group_after_backslash_z(self):
        # 3.14 value. 3.10 and 3.12 say "bad escape \z" at 0, but \z is unsupported, not
        # syntax, on every version, so the error is the later one.
        self.assert_syntax("\\z(", "missing ), unterminated subpattern", 2)

    def test_missing_group_reference_after_backslash_z(self):
        # 3.14 value; 3.10 and 3.12 say "bad escape \z" at 0.
        self.assert_syntax("\\z\\1", "invalid group reference 1", 3)

    def test_unterminated_group_after_possessive(self):
        # 3.12 and 3.14. 3.10 says "multiple repeat" at 2.
        self.assert_syntax("a*+(", "missing ), unterminated subpattern", 3)

    def test_quantifier_after_possessive(self):
        # 3.12 and 3.14. 3.10 says "multiple repeat" at 2.
        self.assert_syntax("a++*", "multiple repeat", 3)

    def test_unbalanced_paren_after_atomic_group(self):
        # 3.12 and 3.14. 3.10 says "unknown extension ?>" at 1.
        self.assert_syntax("(?>a))", "unbalanced parenthesis", 5)

    def test_unbalanced_paren_after_ignorecase(self):
        self.assert_syntax("(?i)a)", "unbalanced parenthesis", 5)

    def test_nothing_to_repeat_after_ignorecase(self):
        self.assert_syntax("(?i)*", "nothing to repeat", 4)

    def test_locale_flag_after_ignorecase(self):
        self.assert_syntax(
            "(?i)(?L)", "bad inline flags: cannot use 'L' flag with a str pattern", 7
        )

    def test_unterminated_class_after_scoped_flags(self):
        self.assert_syntax("(?i:a)[", "unterminated character set", 6)

    def test_global_flags_after_scoped_flags(self):
        # 3.10 only warns.
        self.assert_syntax(
            "(?s:a)(?i)", "global flags not at the start of the expression", 6
        )

    def test_global_flags_after_lookahead(self):
        # 3.10 only warns.
        self.assert_syntax(
            "(?=a)(?i)", "global flags not at the start of the expression", 5
        )

    def test_too_many_branches_after_conditional(self):
        self.assert_syntax(
            "(a)(?(1)a|b|c)", "conditional backref with more than two branches", 11
        )

    def test_repetition_number_too_large_after_lookahead(self):
        self.assert_syntax(
            "(?=a)a{99999999999}", "the repetition number is too large", 6
        )

    def test_variable_width_lookbehind_is_syntax_not_unsupported(self):
        self.assert_syntax(
            "(?<=a*)b", "look-behind requires fixed-width pattern", None
        )


class CaretPositionTests(RejectTestCase):
    """The position lands on the right character at each end and in the middle."""

    def test_position_at_offset_zero(self):
        self.assert_syntax("*a", "nothing to repeat", 0)

    def test_position_in_the_middle(self):
        # The example in docs/03-regex-dialect.md section 5.
        self.assert_syntax("a|*b", "nothing to repeat", 2)

    def test_position_at_the_last_character(self):
        pattern = "ab)"
        self.assert_syntax(pattern, "unbalanced parenthesis", len(pattern) - 1)

    def test_position_one_past_the_end(self):
        pattern = "(?"
        self.assert_syntax(pattern, "unexpected end of pattern", len(pattern))

    def test_position_one_past_the_end_after_a_name(self):
        pattern = "(?P"
        self.assert_syntax(pattern, "unexpected end of pattern", len(pattern))

    def test_unsupported_position_at_the_last_construct(self):
        self.assert_unsupported("abc\\z", "\\z escape", 3)


class SizeLimitTests(RejectTestCase):
    """docs/02-product-spec.md section 9 and docs/06-test-plan.md section 5.3."""

    def test_pattern_at_the_length_limit_is_accepted(self):
        parse("a" * PATTERN_LENGTH_LIMIT)

    def test_pattern_one_over_the_length_limit_is_too_large(self):
        err = self.assert_too_large("a" * (PATTERN_LENGTH_LIMIT + 1), "pattern length")
        # Message format from docs/03-regex-dialect.md section 5.
        self.assertEqual(err.message, "pattern length is 10,001, the limit is 10,000")

    def test_length_is_checked_before_syntax(self):
        # The limit is applied before any parsing work, so a long invalid pattern is
        # too large rather than a syntax error.
        self.assert_too_large("(" + "a" * PATTERN_LENGTH_LIMIT, "pattern length")

    def test_nesting_at_the_depth_limit_is_accepted(self):
        parsed = parse(nested_groups(NESTING_DEPTH_LIMIT))
        self.assertEqual(parsed.group_count, NESTING_DEPTH_LIMIT)

    def test_nesting_one_over_the_depth_limit_is_too_large(self):
        # re compiles 201 nested groups on 3.10, 3.12 and 3.14, so this is a Sisyphus
        # limit, not syntax.
        self.assert_too_large(nested_groups(NESTING_DEPTH_LIMIT + 1), "nesting depth")

    def test_non_capturing_groups_count_toward_nesting_depth(self):
        parse(nested_groups(NESTING_DEPTH_LIMIT, "(?:"))
        self.assert_too_large(
            nested_groups(NESTING_DEPTH_LIMIT + 1, "(?:"), "nesting depth"
        )

    def test_deep_nesting_is_too_large_without_recursion_error(self):
        # 8,001 characters, under the length limit. re itself raises RecursionError on
        # this pattern on 3.10 and 3.14.
        self.assert_too_large(nested_groups(4_000), "nesting depth")

    def test_ten_thousand_nested_groups_is_too_large_without_recursion_error(self):
        # 20,001 characters, so the length limit fires first.
        self.assert_too_large(nested_groups(10_000), "pattern length")


if __name__ == "__main__":
    unittest.main()


class SyntaxBeatsDeferredProblemsTests(RejectTestCase):
    """Rule 2 of docs/03-regex-dialect.md section 1 also outranks problems that are
    not about a construct: a flag passed on the command line, and nesting depth. The
    expected messages are re.compile's for the same pattern (3.10, 3.12, 3.14)."""

    def test_syntax_error_beats_ignorecase_from_flags_argument(self):
        # re.compile("(", re.I): "missing ), unterminated subpattern" at 0.
        self.assert_syntax("(", "missing ), unterminated subpattern", 0, flags="i")

    def test_ignorecase_from_flags_argument_has_no_position(self):
        self.assert_unsupported("a", "IGNORECASE flag", None, flags="i")

    def test_syntax_error_beats_nesting_depth(self):
        # 300 nested groups, then a bad escape inside the innermost one. re's
        # recursive parser handles this depth and reports the escape: pos 300.
        pattern = "(" * 300 + "\\q" + ")" * 300
        self.assert_syntax(pattern, "bad escape \\q", 300)

    def test_nesting_depth_error_names_first_group_past_the_limit(self):
        err = self.assert_too_large(nested_groups(NESTING_DEPTH_LIMIT + 5), "nesting depth")
        # The 201st ( sits at offset 200; the limit is reached there, not at the end.
        self.assertEqual(err.position, NESTING_DEPTH_LIMIT)

    def test_ascii_and_unicode_flag_arguments_together_are_a_syntax_error(self):
        # re.compile("a", re.A | re.U) raises ValueError with this text and no position.
        self.assert_syntax("a", "ASCII and UNICODE flags are incompatible", None, flags="au")


# re raises OverflowError with this text for a repeat count of 4294967295 or more;
# Sisyphus points at the {, as test_repetition_number_too_large records.
TOO_LARGE_REPEAT = "the repetition number is too large"


def int_conversion_error(
    digits: str, without_limit: Tuple[str, int]
) -> Tuple[str, Optional[int]]:
    """The message and position Sisyphus must report for an over-long digit string.

    Where int() refuses it, re.compile raises int()'s ValueError, whose wording differs
    between versions, so the oracle is int() itself. Where int() has no digit limit
    (3.9.13 has none), the number is read and ``without_limit`` applies: the ordinary
    error for a number that large, as the tests for shorter numbers expect.
    """
    try:
        int(digits)
    except ValueError as err:
        return str(err), None
    return without_limit


class HostileInputRegressionTests(RejectTestCase):
    """Found by the adversarial parser review: inputs that let a non-Sisyphus exception
    escape. Expected outcomes are re.compile's on 3.10.22, 3.12.15 and 3.14.7."""

    def test_repeat_count_longer_than_int_digit_limit_is_a_syntax_error(self):
        digits = "1" * 5000
        self.assert_syntax(
            "a{%s}" % digits, *int_conversion_error(digits, (TOO_LARGE_REPEAT, 1))
        )

    def test_repeat_maximum_longer_than_int_digit_limit_is_a_syntax_error(self):
        digits = "1" * 5000
        self.assert_syntax(
            "a{0,%s}" % digits, *int_conversion_error(digits, (TOO_LARGE_REPEAT, 1))
        )

    def test_conditional_group_number_longer_than_int_digit_limit_is_a_syntax_error(self):
        # 3.12 and 3.14 raise the int() ValueError; 3.10 parses conditions differently
        # (a version-table row), and Sisyphus follows 3.12+.
        digits = "1" * 5000
        # Without a limit: re 3.12.15 and 3.14.7 say "invalid group reference" at 5
        # for "()(?(" followed by 20 ones, the offset of the first digit.
        without_limit = ("invalid group reference %s" % digits, 5)
        self.assert_syntax(
            "()(?(%s)a)" % digits, *int_conversion_error(digits, without_limit)
        )

    def test_lone_surrogate_in_named_escape_is_bad_escape(self):
        self.assert_syntax("\\N{\ud800}", "bad escape \\N", 3)

    def test_lone_surrogate_in_named_escape_inside_class_is_bad_escape(self):
        self.assert_syntax("[\\N{\ud800}]", "bad escape \\N", 4)

    def test_lone_surrogate_in_named_escape_at_range_end_is_bad_escape(self):
        self.assert_syntax("[a-\\N{\ud800}]", "bad escape \\N", 6)

    def test_surrogate_after_valid_letter_in_named_escape_is_bad_escape(self):
        self.assert_syntax("\\N{a\udc00}", "bad escape \\N", 4)


class DeferredProblemOrderTests(RejectTestCase):
    """docs/03-regex-dialect.md section 5: after syntax errors, a size limit outranks an
    unsupported construct, wherever each appears."""

    def test_nesting_depth_beats_earlier_unsupported_construct(self):
        self.assert_too_large(
            "(?=x)" + nested_groups(NESTING_DEPTH_LIMIT + 1), "nesting depth"
        )

    def test_nesting_depth_beats_ignorecase_flag_argument(self):
        with self.assertRaises(TooLarge):
            parse(nested_groups(NESTING_DEPTH_LIMIT + 1), "i")
