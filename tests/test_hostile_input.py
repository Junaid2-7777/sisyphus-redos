"""Check empty, malformed, huge and ambiguous input at the validation boundary.

CPython's compiler supplies the syntax oracle via tests.support. Compilation
is enough here. No test in this module runs a regex on a subject string.
"""

from __future__ import annotations

import json
from pathlib import Path
import random
import tempfile
import unittest

from sisyphus import cli, report
from tests import support
from tests.cli_support import ROOT, run_sisyphus


class EmptyInputTests(unittest.TestCase):
    def test_explicit_empty_argument_empty_stream_and_empty_file_are_equivalent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "empty"
            path.touch()
            for source in (("",), ("--stdin",), ("--pattern-file", str(path))):
                with self.subTest(source=source):
                    result = run_sisyphus("check", "--json", *source)
                    self.assertEqual(result.stderr, "")
                    data = json.loads(result.stdout)
                    self.assertEqual(data["pattern"], "")
                    self.assertIsNone(data["error"])
                    self.assertNotIn(data["outcome"], ("REJECTED", "POLYNOMIAL", "EXPONENTIAL"))

    def test_whitespace_and_empty_groups_are_valid_syntax(self):
        for pattern in ("", " ", "()", "(?:)", "(|)", "()*", "(()|())"):
            with self.subTest(pattern=pattern):
                self.assertEqual(support.re_outcome(pattern).status, "ok")
                self.assertIsNone(cli._validate(pattern, "", "search").error)


class SyntaxOracle(unittest.TestCase):
    def assert_syntax(self, pattern: str, flags: str = "") -> None:
        expected = support.expectation(pattern, flags)
        result = cli._validate(pattern, flags, "search")
        error = result.error
        if expected.outcome.status == "ok":
            if error and expected.exact:
                self.assertIn(error.kind, ("unsupported", "too_large"), ascii(pattern))
        else:
            self.assertIsNotNone(error, ascii(pattern))
            if expected.exact:
                self.assertEqual(error.kind, "syntax", ascii(pattern))
                self.assertEqual(error.position, expected.outcome.position, ascii(pattern))
                self.assertEqual(error.message, expected.outcome.message, ascii(pattern))
        text = report.render_text(result)
        self.assertTrue(text.isascii(), ascii(pattern))
        self.assertNotIn("\x1b", text)
        self.assertEqual(result.pattern, pattern)
        wire = report.render_json(result)
        self.assertIn('"pattern":' + json.dumps(pattern) + ",", wire)
        # An independent UTF-16 round trip composes adjacent surrogate pairs
        # exactly as JSON specifies, while leaving lone surrogates untouched.
        units = pattern.encode("utf-16-le", "surrogatepass")
        self.assertEqual(json.loads(wire)["pattern"], units.decode("utf-16-le", "surrogatepass"))


class MalformedInputTests(SyntaxOracle):
    def test_adjacent_surrogates_from_seed_20261219_keep_both_utf16_units(self):
        # RFC 8259 section 7: an escaped high/low pair denotes one scalar.
        # The two code points in this synthetic Python str are not a lone surrogate.
        pattern = "\x00\uda9c\udfe2(?=:-(?P=\u02fb"
        expected = support.re_outcome(pattern)
        self.assertEqual(expected.status, "error")
        result = cli._validate(pattern, "", "search")
        self.assertEqual(result.pattern, pattern)
        wire = report.render_json(result).encode("ascii")
        self.assertIn(br'"\u0000\uda9c\udfe2(?=:-(?P=\u02fb"', wire)
        data = json.loads(wire)
        self.assertEqual(data["pattern"], "\x00\U000b73e2(?=:-(?P=\u02fb")
        self.assertEqual(data["error"]["position"], expected.position)
        self.assert_syntax(pattern)

    def test_missing_group_number_and_same_lookbehind_reference_have_named_errors(self):
        # The two outstanding error rows in docs/12, V8.
        for pattern in (r"(?(0)a)", r"(?<=(a)\1)"):
            with self.subTest(pattern=pattern):
                self.assertEqual(support.re_outcome(pattern).status, "error")
                self.assert_syntax(pattern)

    def test_unterminated_classes(self):
        for pattern in ("[]", "[^]"):
            self.assert_syntax(pattern)

    def test_every_truncation_of_each_textbook_pattern(self):
        corpus = json.loads((ROOT / "corpus" / "textbook.json").read_text(encoding="utf-8"))
        for row in corpus:
            for pattern in support.truncations(row["pattern"]):
                self.assert_syntax(pattern, row["flags"])

    def test_seeded_printable_metacharacter_and_unicode_input(self):
        # Use a separate stream from the parser differential to cover new strings.
        for index, (make, count) in enumerate((
            (support.random_printable, 10000),
            (support.random_metacharacters, 1000),
            (support.random_unicode, 1000),
        )):
            rng = random.Random(support.FUZZ_SEED + 500 + index)
            for _ in range(support.fuzz_count(count)):
                self.assert_syntax(make(rng))

    def test_nul_surrogate_and_newline_survive_the_json_round_trip(self):
        self.assert_syntax("\x00\ud800\n\u202e\u2603")


class HugeInputTests(unittest.TestCase):
    def test_length_precedes_depth_and_depth_precedes_compilation(self):
        # 10,000 group pairs require 20,000 characters. The 5,000-pair line
        # fits the length limit, reaching the independent nesting check.
        lines = ("(" * 10000 + ")" * 10000, "(" * 5000 + ")" * 5000)
        result = run_sisyphus(data=("\n".join(lines) + "\n:quit\n").encode("ascii"))
        self.assertEqual(result.returncode, 0)
        errors = [line for line in result.stderr.splitlines() if line.startswith("error:")]
        self.assertEqual(len(errors), 2)
        self.assertIn("too large: pattern length", errors[0])
        self.assertIn("too large: nesting depth", errors[1])
        self.assertIn("^ position 200", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_many_alternatives_ranges_and_large_counts_can_be_validated(self):
        # One child under the watchdog in cli_support. Every line is complete
        # and within the parser's length and depth bounds.
        patterns = [
            "|".join(["a"] * 5000), "[" + "b-d" * 3000 + "]",
            "[\x00-\U0010ffff]", "a{1000000}", "(a{1000}){1000}",
            "((a{50}){50}){50}",
        ]
        result = run_sisyphus(data=("\n".join(patterns) + "\n:quit\n").encode("utf-8"))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.stdout.count("verdict   "), len(patterns))


class AmbiguousInputTests(SyntaxOracle):
    def test_braces_brackets_escapes_and_flags_follow_the_compiler(self):
        for pattern in (
            "a{", "a{}", "a{,}", "a{1,", "{1}", "[a-]", "[-a]", r"[a\-z]", "[--a]",
            "[]]", "[^]]", "[]", r"\08", r"\012", r"\1", r"\10", "(?i)", "a(?i)",
            "a|", "|a", "|", "^*", "$*", r"\b+",
        ):
            with self.subTest(pattern=pattern):
                self.assert_syntax(pattern)
