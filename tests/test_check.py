"""Check the subprocess interface against docs/02 sections 5 to 8 and docs/03."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from sisyphus import cli
from tests.cli_support import COMMAND, ROOT, run_sisyphus


class CheckCommandTests(unittest.TestCase):
    def test_global_and_command_help(self):
        for args in (("--help",), ("check", "--help")):
            with self.subTest(args=args):
                result = run_sisyphus(*args)
                self.assertEqual(result.returncode, 0)
                self.assertEqual(result.stderr, "")
                self.assertIn("usage: python -m sisyphus", result.stdout)
                self.assertIn("check", result.stdout)
                self.assertNotIn("\x1b", result.stdout)
                if args[0] == "check":
                    for option in ("--pattern-file", "--stdin", "--mode", "--flags", "--json"):
                        self.assertIn(option, result.stdout)

    def test_sources_preserve_the_same_pattern_including_spaces_and_backslashes(self):
        pattern = r"  \t[abc  "
        raw = pattern.encode("utf-8")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "my regex.txt"
            path.write_bytes(raw + b"\r\n")
            options = ("check", "--json", "--mode", "match", "--flags", "ms")
            positional = run_sisyphus(*options, pattern)
            stdin = run_sisyphus(*options, "--stdin", data=raw + b"\n")
            file = run_sisyphus(*options, "--pattern-file", str(path))
        for result in (positional, stdin, file):
            self.assertEqual(result.stderr, "")
            self.assertEqual(result.returncode, 2)
            data = json.loads(result.stdout)
            self.assertEqual(data["pattern"], pattern)
            self.assertEqual(data["mode"], "match")
            self.assertEqual(data["flags"], "ms")
            self.assertEqual(data["outcome"], "REJECTED")
            self.assertEqual(data["error"]["kind"], "syntax")
            self.assertEqual(data["error"]["position"], 4)
        self.assertEqual(positional.stdout, stdin.stdout)
        self.assertEqual(positional.stdout, file.stdout)

    def test_check_without_a_pattern_remains_a_usage_error(self):
        result = run_sisyphus("check")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("usage: python -m sisyphus check", result.stderr)
        self.assertIn("error:", result.stderr)

    def test_pattern_starting_with_a_dash_after_double_dash(self):
        result = run_sisyphus("check", "--no-color", "--", "--mode")
        self.assertIn("pattern   --mode\n", result.stdout)
        self.assertIn("mode      search", result.stdout)
        self.assertNotIn("\x1b", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_syntax_error_goes_to_stderr_with_a_caret(self):
        result = run_sisyphus("check", "a|*b")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr.splitlines(), [
            "error: syntax: nothing to repeat", "  a|*b", "    ^ position 2",
        ])

    def test_known_unsupported_flag_is_a_pattern_rejection(self):
        result = run_sisyphus("check", "sample", "--flags", "i", "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "")
        data = json.loads(result.stdout)
        self.assertEqual(data["outcome"], "REJECTED")
        self.assertEqual(data["error"], {
            "kind": "unsupported", "message": "IGNORECASE flag",
            "position": None, "feature": "IGNORECASE flag", "limit": None,
        })

    def test_syntax_wins_over_an_unsupported_flag(self):
        result = run_sisyphus("check", "--flags", "i", "[", "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, "")
        error = json.loads(result.stdout)["error"]
        self.assertEqual(error["kind"], "syntax")
        self.assertEqual(error["position"], 0)

    def test_unknown_command_and_control_characters_cannot_add_a_diagnostic(self):
        result = run_sisyphus("missing\n\x1b[31m")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertNotIn("\x1b", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.stderr.count("error:"), 1)

    def test_directory_and_missing_file_are_input_errors_with_the_path(self):
        with tempfile.TemporaryDirectory() as directory:
            for path in (Path(directory), Path(directory) / "missing.txt"):
                with self.subTest(path=path):
                    result = run_sisyphus("check", "--pattern-file", str(path))
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(len(result.stderr.splitlines()), 1)
                    self.assertIn(str(path), result.stderr)
                    self.assertNotIn("Traceback", result.stderr)

    def test_invalid_utf8_goes_to_stderr_even_in_json_mode(self):
        raw = b"a\xc3\xa9\xff"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.txt"
            path.write_bytes(raw)
            for args in (("--stdin",), ("--pattern-file", str(path))):
                with self.subTest(args=args):
                    result = run_sisyphus("check", "--json", *args, data=raw)
                    self.assertEqual(result.returncode, 2)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, "error: input is not valid UTF-8 at byte 3\n")


class ArgumentTests(unittest.TestCase):
    def test_a_second_flags_option_cannot_hide_an_unknown_letter(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["check", "a", "--flags", "q", "--flags", "m"])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("--flags", err.getvalue())
        self.assertIn("q", err.getvalue())

    def test_repeating_flags_cannot_discard_an_unsupported_option(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["check", "a", "--flags", "i", "--flags", "m"])
        self.assertEqual(code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("--flags", err.getvalue())

    def test_absent_or_closed_stdin_is_an_input_error(self):
        closed = io.TextIOWrapper(io.BytesIO())
        closed.close()
        for stream in (None, closed):
            for args in ([], ["check", "--stdin"]):
                with self.subTest(stream=stream, args=args):
                    out, err = io.StringIO(), io.StringIO()
                    with patch("sys.stdin", stream), redirect_stdout(out), redirect_stderr(err):
                        code = cli.main(args)
                    self.assertEqual(code, 2)
                    self.assertIn("input", err.getvalue())
                    self.assertNotIn("internal error", err.getvalue())

    def test_unknown_flags_are_escaped_and_cannot_forge_a_second_line(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(["check", "--flags", "a\nq\t\x1b", "test"])
        self.assertEqual(code, 2)
        self.assertIn(r"a\nq\t\x1b", err.getvalue())
        self.assertEqual(err.getvalue().splitlines()[-1][:6], "error:")

    def test_invalid_step_limit_has_a_specific_diagnostic(self):
        for value in ("", "0", "000", "1.5", "-1", "many", "1_2", "\u0661"):
            with self.subTest(value=value):
                err = io.StringIO()
                with redirect_stderr(err):
                    code = cli.main(["check", "test", "--max-steps=" + value])
                self.assertEqual(code, 2)
                self.assertIn("--max-steps requires a positive integer", err.getvalue())

    def test_no_performance_result_cannot_be_reported_as_success(self):
        for threshold in ("polynomial", "exponential"):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                # (a+)+ unanchored is UNPROVEN, "no witness" (open question T1).
                code = cli.main(["check", "--json", "--fail-on", threshold, "(a+)+"])
            data = json.loads(out.getvalue())
            self.assertEqual(code, 3)
            self.assertEqual(data["outcome"], "UNPROVEN")
            self.assertIn("no witness", data["explanation"]["summary"])
            self.assertEqual(err.getvalue(), "")

    def test_usage_errors_are_detected_before_any_input_is_read(self):
        for args in (
            ("a", "b"), ("a", "--stdin"), ("--stdin", "--pattern-file", "f"),
            ("a", "--pattern-file", "f"), ("--pattern-file",), ("--stdin", "--stdin"),
            ("--pattern-file", "f", "--pattern-file", "g"),
            ("--stdin", "--mode"), ("--stdin", "--mode", "all"),
            ("--stdin", "--flags", "q"), ("--stdin", "--flags", "\x1b\n"),
            ("--stdin", "--fail-on", "all"), ("--stdin", "--max-steps", "0"),
            ("--stdin", "--max-steps", "-2"), ("--stdin", "--max-steps", "four"),
            ("--stdin", "--js"), ("--stdin", "--unknown"),
        ):
            with self.subTest(args=args):
                out, err = io.StringIO(), io.StringIO()
                with patch("sys.stdin") as stream, redirect_stdout(out), redirect_stderr(err):
                    code = cli.main(["check", *args])
                stream.buffer.read.assert_not_called()
                self.assertEqual(code, 2)
                self.assertEqual(out.getvalue(), "")
                diagnostic = err.getvalue()
                self.assertIn("usage: ", diagnostic)
                self.assertEqual(diagnostic.count("error:"), 1)
                self.assertNotIn("Traceback", diagnostic)
                self.assertNotIn("\x1b", diagnostic)

    def test_unexpected_exception_has_its_own_exit_and_no_private_detail(self):
        out, err = io.StringIO(), io.StringIO()
        # check parses through verdict.decide.
        with patch("sisyphus.verdict.parse", side_effect=RuntimeError("private detail")):
            with redirect_stdout(out), redirect_stderr(err):
                self.assertEqual(cli.main(["check", "abc"]), 70)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("internal error", err.getvalue())
        self.assertIn("issue", err.getvalue())
        self.assertNotIn("private detail", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


class TerminalTests(unittest.TestCase):
    def test_only_a_capable_terminal_gets_color_and_both_opt_outs_win(self):
        for tty, term, no_color, extra, expect in (
            (True, "xterm-256color", False, [], True),
            (True, "xterm-256color", True, [], False),
            (True, "xterm-256color", False, ["--no-color"], False),
            (True, "xterm-256color", False, ["--json"], False),
            (False, "xterm-256color", False, [], False),
            (True, "dumb", False, [], False),
        ):
            with self.subTest(tty=tty, term=term, no_color=no_color, extra=extra):
                out = io.StringIO()
                env = {"TERM": term}
                if no_color:
                    env["NO_COLOR"] = ""
                with patch.dict(os.environ, env, clear=True), redirect_stdout(out):
                    with patch.object(out, "isatty", return_value=tty):
                        cli.main(["check", *extra, "name"])
                self.assertEqual("\x1b[" in out.getvalue(), expect)
                if expect:
                    self.assertIn("\x1b[0m", out.getvalue())


class OutputPipeTests(unittest.TestCase):
    def test_closed_pipe_during_flush_is_quiet_even_at_interpreter_shutdown(self):
        # Close the only reader before starting Python, so there is no race.
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as output:
            result = subprocess.run(
                COMMAND + ["check", "--json", "test"], cwd=ROOT,
                stdout=output, stderr=subprocess.PIPE, timeout=60,
            )
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.returncode, 0)
