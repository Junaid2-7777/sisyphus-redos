"""The command line, run as a child process exactly as a judge would run it."""

from __future__ import annotations

import platform
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from sisyphus import __version__, cli
from tests.cli_support import ROOT, run_sisyphus


class VersionTests(unittest.TestCase):
    def test_version_names_tool_and_python_and_exits_zero(self):
        result = run_sisyphus("--version")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            result.stdout.strip(),
            "sisyphus %s (Python %s)" % (__version__, platform.python_version()),
        )

    def test_version_matches_pyproject(self):
        metadata = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn('version = "%s"' % __version__, metadata)


class PromptTests(unittest.TestCase):
    def test_no_arguments_open_the_prompt_and_eof_exits_cleanly(self):
        result = run_sisyphus()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertTrue(result.stdout.startswith("sisyphus " + __version__ + " "))
        self.assertIn(":help", result.stdout)
        self.assertIn("pattern> ", result.stdout)

    def test_help_raw_lines_mode_changes_and_quit(self):
        result = run_sisyphus(
            data=b":help\r\nabc\r\n:mode match\n\\t\n:mode fullmatch\n  x  \n:quit\nignored\n"
        )
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        self.assertGreaterEqual(result.stdout.count(":mode"), 2)
        self.assertIn("pattern   abc", result.stdout)
        self.assertIn(r"pattern   \t", result.stdout)
        self.assertIn("pattern     x  \n", result.stdout)
        self.assertEqual([line for line in result.stdout.splitlines() if line.startswith("mode  ")],
                         ["mode      search", "mode      match", "mode      fullmatch"])
        self.assertNotIn("ignored", result.stdout)

    def test_prompt_recovers_from_usage_syntax_and_encoding_errors(self):
        result = run_sisyphus(data=b":mode invalid\n[\n\xff\nok\n:quit\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn(":mode", result.stderr)
        self.assertIn("unterminated character set", result.stderr)
        self.assertIn("not valid UTF-8 at byte 0", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("pattern   ok", result.stdout)
        self.assertIn("mode      search", result.stdout)

    def test_ctrl_c_is_clean_even_in_the_middle_of_reading_a_line(self):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch.object(sys, "stdin") as stream:
            stream.buffer.readline.side_effect = KeyboardInterrupt
            self.assertEqual(cli.main([]), 0)
        self.assertIn("pattern> ", out.getvalue())
        self.assertEqual(err.getvalue(), "")

    def test_blank_line_colon_literals_and_unterminated_last_line(self):
        result = run_sisyphus(data=b"\n:modem\n:hello\nlast")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, "")
        for pattern in ("''", ":modem", ":hello", "last"):
            self.assertIn("pattern   " + pattern + "\n", result.stdout)

    def test_overlong_line_is_one_error_and_the_next_line_is_still_raw(self):
        result = run_sisyphus(data=b"x" * 10001 + b"\nnext\n")
        self.assertEqual(result.returncode, 0)
        self.assertIn("pattern   next", result.stdout)
        self.assertEqual(result.stderr.count("too large"), 1)

    def test_stopped_read_cannot_turn_a_line_fragment_into_a_new_request(self):
        result = run_sisyphus(data=b"x" * 40003 + b"fragment\n")
        self.assertEqual(result.returncode, 2)
        self.assertIn("at least 10,001", result.stderr)
        self.assertNotIn("fragment", result.stdout)


class UsageErrorTests(unittest.TestCase):

    def test_unknown_option_is_a_usage_error_with_exit_code_2(self):
        result = run_sisyphus("--no-such-option")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
