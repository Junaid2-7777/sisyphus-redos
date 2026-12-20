"""Error types, their JSON form, and the caret rendering a user sees on standard error.

Every expected string here is written by hand from the examples and rules in
docs/03-regex-dialect.md section 5 and docs/02-product-spec.md sections 8 and 9. Where a
caret column is not obvious, the comment next to it counts the columns.
"""

from __future__ import annotations

import json
import unittest

from sisyphus import limits
from sisyphus.errors import (
    PatternError,
    RegexSyntaxError,
    SisyphusError,
    TooLarge,
    UnsupportedFeature,
    UsageError,
    error_to_json,
    escape_for_display,
    render_error,
)


class ErrorTypeTests(unittest.TestCase):
    def test_every_error_is_a_sisyphus_error(self):
        for err in (
            RegexSyntaxError("nothing to repeat", 2),
            UnsupportedFeature("backreference", 4),
            TooLarge("pattern length", 15204, 10000),
            UsageError("no command given"),
        ):
            self.assertIsInstance(err, SisyphusError)
            self.assertIsInstance(err, Exception)

    def test_pattern_errors_share_one_base(self):
        for err in (
            RegexSyntaxError("nothing to repeat", 2),
            UnsupportedFeature("backreference", 4),
            TooLarge("pattern length", 15204, 10000),
        ):
            self.assertIsInstance(err, PatternError)
        self.assertNotIsInstance(UsageError("x"), PatternError)

    def test_syntax_error_fields(self):
        err = RegexSyntaxError("nothing to repeat", 2)
        self.assertEqual(err.kind, "syntax")
        self.assertEqual(err.message, "nothing to repeat")
        self.assertEqual(err.position, 2)
        self.assertIsNone(err.feature)
        self.assertIsNone(err.limit)

    def test_syntax_error_position_may_be_none(self):
        self.assertIsNone(RegexSyntaxError("unknown flag", None).position)

    def test_unsupported_feature_fields(self):
        err = UnsupportedFeature("backreference", 4)
        self.assertEqual(err.kind, "unsupported")
        self.assertEqual(err.message, "backreference")
        self.assertEqual(err.feature, "backreference")
        self.assertEqual(err.position, 4)
        self.assertIsNone(err.limit)

    def test_too_large_fields(self):
        err = TooLarge("pattern length", 15204, 10000)
        self.assertEqual(err.kind, "too_large")
        self.assertEqual(err.limit, "pattern length")
        self.assertIsNone(err.feature)
        self.assertIsNone(err.position)

    def test_too_large_keeps_a_position_when_given(self):
        self.assertEqual(TooLarge("nesting depth", 201, 200, 200).position, 200)

    def test_too_large_message_uses_thousands_separators(self):
        err = TooLarge("pattern length", 15204, 10000)
        self.assertEqual(err.message, "pattern length is 15,204, the limit is 10,000")

    def test_too_large_message_without_separators_below_one_thousand(self):
        err = TooLarge("nesting depth", 201, 200)
        self.assertEqual(err.message, "nesting depth is 201, the limit is 200")

    def test_too_large_message_with_millions(self):
        err = TooLarge("pair-product nodes", 2000001, 2000000)
        self.assertEqual(
            err.message, "pair-product nodes is 2,000,001, the limit is 2,000,000"
        )

    def test_str_shows_kind_then_message(self):
        self.assertEqual(
            str(RegexSyntaxError("nothing to repeat", 2)), "syntax: nothing to repeat"
        )
        self.assertEqual(
            str(UnsupportedFeature("lookahead", 0)), "unsupported: lookahead"
        )

    def test_str_shows_too_large_kind_with_a_space(self):
        self.assertEqual(
            str(TooLarge("pattern length", 15204, 10000)),
            "too large: pattern length is 15,204, the limit is 10,000",
        )

    def test_usage_error_is_message_only(self):
        err = UsageError("unknown flag q")
        self.assertEqual(err.message, "unknown flag q")
        self.assertEqual(str(err), "unknown flag q")

    def test_errors_can_be_raised_and_caught_as_sisyphus_error(self):
        with self.assertRaises(SisyphusError):
            raise RegexSyntaxError("multiple repeat", 2)


class JsonTests(unittest.TestCase):
    def test_syntax_error_matches_the_spec_example(self):
        # The example object in docs/02-product-spec.md section 8, byte for byte.
        err = RegexSyntaxError("nothing to repeat", 2)
        self.assertEqual(
            json.dumps(error_to_json(err)),
            '{"kind": "syntax", "message": "nothing to repeat", "position": 2, '
            '"feature": null, "limit": null}',
        )

    def test_keys_are_in_the_frozen_order_for_every_kind(self):
        for err in (
            RegexSyntaxError("nothing to repeat", 2),
            UnsupportedFeature("lookbehind", 0),
            TooLarge("pattern length", 15204, 10000),
        ):
            self.assertEqual(
                list(error_to_json(err)),
                ["kind", "message", "position", "feature", "limit"],
            )

    def test_unsupported_json(self):
        self.assertEqual(
            error_to_json(UnsupportedFeature("backreference", 4)),
            {
                "kind": "unsupported",
                "message": "backreference",
                "position": 4,
                "feature": "backreference",
                "limit": None,
            },
        )

    def test_too_large_json_uses_underscore_kind(self):
        self.assertEqual(
            error_to_json(TooLarge("pattern length", 15204, 10000)),
            {
                "kind": "too_large",
                "message": "pattern length is 15,204, the limit is 10,000",
                "position": None,
                "feature": None,
                "limit": "pattern length",
            },
        )

    def test_json_message_is_not_escaped(self):
        # JSON carries the raw text; json.dumps does its own escaping.
        err = RegexSyntaxError("bad character range \u00e9-a", 1)
        self.assertEqual(error_to_json(err)["message"], "bad character range \u00e9-a")


class EscapeForDisplayTests(unittest.TestCase):
    def test_printable_ascii_is_unchanged(self):
        text = "".join(chr(c) for c in range(0x20, 0x7F))
        shown, columns = escape_for_display(text)
        self.assertEqual(shown, text)
        self.assertEqual(columns, list(range(len(text) + 1)))

    def test_backslash_is_not_doubled(self):
        self.assertEqual(escape_for_display("(a+)\\1"), ("(a+)\\1", [0, 1, 2, 3, 4, 5, 6]))

    def test_empty_text_has_one_column_for_one_past_the_end(self):
        self.assertEqual(escape_for_display(""), ("", [0]))

    def test_tab_newline_and_carriage_return_use_short_escapes(self):
        shown, columns = escape_for_display("a\tb\nc\rd")
        self.assertEqual(shown, "a\\tb\\nc\\rd")
        # a=0, \t=1-2, b=3, \n=4-5, c=6, \r=7-8, d=9, end=10
        self.assertEqual(columns, [0, 1, 3, 4, 6, 7, 9, 10])

    def test_nul_is_shown_as_hex_escape(self):
        shown, columns = escape_for_display("a\x00b")
        self.assertEqual(shown, "a\\x00b")
        self.assertEqual(columns, [0, 1, 5, 6])

    def test_other_controls_and_delete_are_hex_escapes(self):
        self.assertEqual(escape_for_display("\x1b\x7f")[0], "\\x1b\\x7f")

    def test_latin1_is_hex_escape_in_lowercase(self):
        self.assertEqual(escape_for_display("\u00e9\u00ff")[0], "\\xe9\\xff")

    def test_bmp_character_is_four_digit_escape(self):
        shown, columns = escape_for_display("\u20acx")
        self.assertEqual(shown, "\\u20acx")
        self.assertEqual(columns, [0, 6, 7])

    def test_astral_character_is_eight_digit_escape(self):
        shown, columns = escape_for_display("\U0001f600x")
        self.assertEqual(shown, "\\U0001f600x")
        self.assertEqual(columns, [0, 10, 11])

    def test_lone_surrogates_do_not_crash(self):
        shown, columns = escape_for_display("\ud800\udfff")
        self.assertEqual(shown, "\\ud800\\udfff")
        self.assertEqual(columns, [0, 6, 12])

    def test_output_is_always_ascii(self):
        text = "".join(chr(c) for c in range(0, 0x300)) + "\ud83d\U0010ffff"
        shown, _ = escape_for_display(text)
        shown.encode("ascii")


class RenderErrorTests(unittest.TestCase):
    def test_syntax_error_matches_the_doc_example(self):
        self.assertEqual(
            render_error(RegexSyntaxError("nothing to repeat", 2), "a|*b"),
            "error: syntax: nothing to repeat\n"
            "  a|*b\n"
            "    ^ position 2",
        )

    def test_unsupported_error_matches_the_doc_example(self):
        self.assertEqual(
            render_error(UnsupportedFeature("backreference", 4), "(a+)\\1"),
            "error: unsupported: backreference\n"
            "  (a+)\\1\n"
            "      ^ position 4\n"
            '  Sisyphus does not analyse backreferences. See "Limits" in the README.',
        )

    def test_too_large_without_position_is_one_line(self):
        self.assertEqual(
            render_error(TooLarge("pattern length", 15204, 10000), "a" * 15204),
            "error: too large: pattern length is 15,204, the limit is 10,000",
        )

    def test_too_large_with_position_shows_the_caret(self):
        self.assertEqual(
            render_error(TooLarge("nesting depth", 201, 200, 1), "(("),
            "error: too large: nesting depth is 201, the limit is 200\n"
            "  ((\n"
            "   ^ position 1",
        )

    def test_syntax_error_without_position_is_one_line(self):
        self.assertEqual(
            render_error(RegexSyntaxError("unknown flag", None), "(?z)"),
            "error: syntax: unknown flag",
        )

    def test_caret_at_offset_zero(self):
        self.assertEqual(
            render_error(RegexSyntaxError("nothing to repeat", 0), "*a"),
            "error: syntax: nothing to repeat\n  *a\n  ^ position 0",
        )

    def test_caret_at_last_character(self):
        self.assertEqual(
            render_error(RegexSyntaxError("unbalanced parenthesis", 1), "a)"),
            "error: syntax: unbalanced parenthesis\n  a)\n   ^ position 1",
        )

    def test_caret_one_past_the_end(self):
        self.assertEqual(
            render_error(
                RegexSyntaxError("missing ), unterminated subpattern", 2), "(a"
            ),
            "error: syntax: missing ), unterminated subpattern\n"
            "  (a\n"
            "    ^ position 2",
        )

    def test_caret_one_past_the_end_of_empty_pattern(self):
        self.assertEqual(
            render_error(RegexSyntaxError("x", 0), ""),
            "error: syntax: x\n  \n  ^ position 0",
        )

    def test_no_trailing_newline(self):
        text = render_error(RegexSyntaxError("nothing to repeat", 2), "a|*b")
        self.assertFalse(text.endswith("\n"))

    def test_caret_shifts_past_escaped_nul(self):
        # "\x00*" shows as 4 columns for the NUL, so '*' at index 1 sits at column 4.
        self.assertEqual(
            render_error(RegexSyntaxError("nothing to repeat", 1), "\x00*"),
            "error: syntax: nothing to repeat\n"
            "  \\x00*\n"
            "      ^ position 1",
        )

    def test_caret_shifts_past_escaped_newline_and_tab(self):
        # "\n\t*": \n = columns 0-1, \t = columns 2-3, '*' at column 4.
        self.assertEqual(
            render_error(RegexSyntaxError("nothing to repeat", 2), "\n\t*"),
            "error: syntax: nothing to repeat\n"
            "  \\n\\t*\n"
            "      ^ position 2",
        )

    def test_caret_points_at_start_of_an_escaped_character(self):
        # The caret marks the first column of the escape, the backslash.
        self.assertEqual(
            render_error(RegexSyntaxError("x", 1), "a\u00e9b"),
            "error: syntax: x\n  a\\xe9b\n   ^ position 1",
        )

    def test_caret_shifts_past_non_ascii_character(self):
        # "\u20ac" shows as 6 columns, so 'b' at index 2 sits at column 1 + 6 = 7.
        self.assertEqual(
            render_error(RegexSyntaxError("x", 2), "a\u20acb"),
            "error: syntax: x\n  a\\u20acb\n         ^ position 2",
        )

    def test_caret_shifts_past_astral_character(self):
        # U+1F600 is one character in a Python str and shows as 10 columns.
        self.assertEqual(
            render_error(RegexSyntaxError("x", 1), "\U0001f600*"),
            "error: syntax: x\n  \\U0001f600*\n            ^ position 1",
        )

    def test_caret_shifts_past_lone_surrogate(self):
        self.assertEqual(
            render_error(RegexSyntaxError("x", 2), "a\ud800b"),
            "error: syntax: x\n  a\\ud800b\n         ^ position 2",
        )

    def test_caret_one_past_the_end_after_escapes(self):
        self.assertEqual(
            render_error(RegexSyntaxError("x", 2), "\\\x00"),
            "error: syntax: x\n  \\\\x00\n       ^ position 2",
        )

    def test_message_with_non_ascii_is_escaped_on_the_first_line(self):
        # A message can quote pattern text, so the first line is made ASCII-safe too.
        self.assertEqual(
            render_error(RegexSyntaxError("bad character range \u00e9-a", 0), "[\u00e9-a]"
            ).split("\n")[0],
            "error: syntax: bad character range \\xe9-a",
        )

    def test_rendered_text_is_always_ascii(self):
        pattern = "\U0001f600\ud800\x00\u00e9" * 80
        render_error(UnsupportedFeature("lookahead", 170), pattern).encode("ascii")


class UnsupportedHintTests(unittest.TestCase):
    def hint(self, feature: str) -> str:
        return render_error(UnsupportedFeature(feature, 0), "x").split("\n")[-1]

    def test_hint_phrases_for_each_rejected_feature(self):
        expected = {
            "backreference": "backreferences",
            "lookahead": "lookahead assertions",
            "lookbehind": "lookbehind assertions",
            "conditional group": "conditional groups",
            "possessive quantifier": "possessive quantifiers",
            "atomic group": "atomic groups",
            "IGNORECASE flag": "case-insensitive matching",
            "scoped flags": "scoped flags",
            "bytes pattern": "bytes patterns",
        }
        for feature, phrase in expected.items():
            with self.subTest(feature=feature):
                self.assertEqual(
                    self.hint(feature),
                    '  Sisyphus does not analyse %s. See "Limits" in the README.'
                    % phrase,
                )

    def test_z_escape_hint_says_what_to_write_instead(self):
        self.assertEqual(
            self.hint("\\z escape"),
            '  Sisyphus does not analyse the \\z escape. Write \\Z instead. '
            'See "Limits" in the README.',
        )

    def test_unknown_feature_falls_back_to_its_own_name(self):
        self.assertEqual(
            self.hint("frobnication"),
            '  Sisyphus does not analyse frobnication. See "Limits" in the README.',
        )

    def test_syntax_and_too_large_errors_have_no_hint(self):
        self.assertNotIn(
            "Sisyphus does not analyse",
            render_error(RegexSyntaxError("nothing to repeat", 2), "a|*b"),
        )
        self.assertNotIn(
            "Sisyphus does not analyse",
            render_error(TooLarge("nesting depth", 201, 200, 0), "("),
        )


class LongPatternWindowTests(unittest.TestCase):
    """Patterns over 200 characters show 60 original characters: the 30 before the
    position, the character at it, and the 29 after, shifted inward at either end."""

    def render_lines(self, pattern: str, position: int):
        return render_error(RegexSyntaxError("x", position), pattern).split("\n")[1:]

    def test_pattern_of_exactly_200_characters_is_shown_whole(self):
        pattern = "a" * 199 + "*"
        echo, caret = self.render_lines(pattern, 199)
        self.assertEqual(echo, "  " + pattern)
        self.assertEqual(caret, "  " + " " * 199 + "^ position 199")

    def test_window_in_the_middle_has_dots_at_both_ends(self):
        pattern = "a" * 100 + "X" + "b" * 199
        echo, caret = self.render_lines(pattern, 100)
        # Characters 70..129: 30 a's, the X, 29 b's.
        self.assertEqual(echo, "  ..." + "a" * 30 + "X" + "b" * 29 + "...")
        # 3 columns of "..." then 30 a's put the X at column 33.
        self.assertEqual(caret, "  " + " " * 33 + "^ position 100")

    def test_window_at_the_start_has_dots_only_at_the_end(self):
        pattern = "X" + "a" * 300
        echo, caret = self.render_lines(pattern, 0)
        self.assertEqual(echo, "  X" + "a" * 59 + "...")
        self.assertEqual(caret, "  ^ position 0")

    def test_window_near_the_start_is_shifted_to_begin_at_zero(self):
        pattern = "0123456789" + "a" * 291
        echo, caret = self.render_lines(pattern, 5)
        self.assertEqual(echo, "  0123456789" + "a" * 50 + "...")
        self.assertEqual(caret, "  " + " " * 5 + "^ position 5")

    def test_window_at_the_last_character_has_dots_only_at_the_start(self):
        pattern = "a" * 250 + "X"
        echo, caret = self.render_lines(pattern, 250)
        # Characters 191..250: 59 a's and the X.
        self.assertEqual(echo, "  ..." + "a" * 59 + "X")
        self.assertEqual(caret, "  " + " " * (3 + 59) + "^ position 250")

    def test_window_one_past_the_end(self):
        pattern = "(" + "a" * 250
        echo, caret = self.render_lines(pattern, 251)
        # The last 60 characters, then the caret just after them.
        self.assertEqual(echo, "  ..." + "a" * 60)
        self.assertEqual(caret, "  " + " " * (3 + 60) + "^ position 251")

    def test_pattern_of_201_characters_is_windowed(self):
        pattern = "a" * 200 + "*"
        echo, _ = self.render_lines(pattern, 200)
        self.assertEqual(echo, "  ..." + "a" * 59 + "*")

    def test_window_escapes_characters_inside_it_and_shifts_the_caret(self):
        pattern = "a" * 100 + "\n" + "X" + "b" * 199
        echo, caret = self.render_lines(pattern, 101)
        # Characters 71..130: 29 a's, the newline, the X, 29 b's.
        self.assertEqual(echo, "  ..." + "a" * 29 + "\\n" + "X" + "b" * 29 + "...")
        # 3 + 29 + 2 columns before the X.
        self.assertEqual(caret, "  " + " " * 34 + "^ position 101")

    def test_unsupported_hint_follows_a_windowed_echo(self):
        pattern = "a" * 150 + "(?=b)" + "c" * 150
        lines = render_error(UnsupportedFeature("lookahead", 150), pattern).split("\n")
        self.assertEqual(len(lines), 4)
        self.assertEqual(lines[0], "error: unsupported: lookahead")
        self.assertEqual(lines[1], "  ..." + "a" * 30 + "(?=b)" + "c" * 25 + "...")
        self.assertEqual(lines[2], "  " + " " * 33 + "^ position 150")


class LimitsTests(unittest.TestCase):
    # docs/02-product-spec.md section 9.
    EXPECTED = {
        "MAX_PATTERN_LENGTH": 10000,
        "MAX_NESTING_DEPTH": 200,
        "MAX_PROGRAM_SIZE": 20000,
        "MAX_COUNTED_COPIES": 64,
        "MAX_AUTOMATON_STATES": 4000,
        "MAX_PAIR_NODES": 2000000,
        "MAX_TRIPLE_NODES": 2000000,
        "MAX_PRODUCT_STEPS": 2000000,
        "MAX_TRANSITION_CHECKS": 500000,
        "MAX_CHARSET_WORK": 5000000,
        "MAX_CACHED_INTERVALS": 500000,
        "MAX_STEPS_PER_RUN": 500000,
        "MAX_TOTAL_STEPS": 5000000,
        "MAX_EPSILON_PATHS": 2000,
        "MAX_EPSILON_STEPS": 1000000,
        "MAX_CANDIDATES": 20,
        "MAX_ALPHABET_ATOMS": 256,
        "MAX_SET_SEARCH_STEPS": 5000000,
        "MAX_LINEAR_PATHS": 100,
        "MAX_ATTACK_LENGTH": 500000,
        "MAX_SCAN_FILE_BYTES": 5242880,
        "MAX_SCAN_FILES": 100000,
    }

    def test_limit_values_match_the_spec_table(self):
        for name, value in self.EXPECTED.items():
            with self.subTest(name=name):
                self.assertEqual(getattr(limits, name), value)

    def test_every_limit_value_is_pinned(self):
        constants = {name for name in dir(limits) if name.startswith("MAX_")}
        self.assertEqual(constants, set(self.EXPECTED))

    def test_every_limit_has_a_human_name_and_no_name_is_orphaned(self):
        constants = {name for name in dir(limits) if name.startswith("MAX_")}
        self.assertEqual(set(limits.LIMIT_NAMES), constants)

    def test_human_names(self):
        self.assertEqual(limits.LIMIT_NAMES["MAX_PATTERN_LENGTH"], "pattern length")
        self.assertEqual(limits.LIMIT_NAMES["MAX_NESTING_DEPTH"], "nesting depth")
        self.assertEqual(
            limits.LIMIT_NAMES["MAX_COUNTED_COPIES"], "counted repeat copies"
        )
        self.assertEqual(limits.LIMIT_NAMES["MAX_SCAN_FILE_BYTES"], "scan file size")

    def test_human_names_are_distinct(self):
        names = list(limits.LIMIT_NAMES.values())
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
