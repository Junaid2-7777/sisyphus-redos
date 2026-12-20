"""The banner changes with terminal capabilities, the prompt contract does not."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import os
import sys
import unittest
from unittest.mock import patch

from sisyphus import cli
from tests.cli_support import ROOT, run_sisyphus

# Hand layout of eight five-column glyphs and seven separators.
LETTERS = [
    " #### #####  #### #   # ####  #   # #   #  ####",
    "#       #   #      # #  #   # #   # #   # #",
    " ###    #    ###    #   ####  ##### #   #  ###",
    "    #   #       #   #   #     #   # #   #     #",
    "####  ##### ####    #   #     #   #  ###  ####",
]


class BannerTests(unittest.TestCase):
    def test_width_and_height_choose_a_complete_design(self):
        from sisyphus.tui import banner

        art = (ROOT / "ascii-art.txt").read_text(encoding="ascii").splitlines()
        self.assertEqual(len(art), 50)
        self.assertEqual(max(map(len, art)), 150)
        self.assertEqual(banner(150, 60, False).splitlines(), art + [""] + LETTERS)
        for width, height in ((149, 60), (150, 59), (47, 24)):
            self.assertEqual(banner(width, height, False).splitlines(), LETTERS)
        for width in (8, 20, 46):
            self.assertEqual(banner(width, 24, False), "SISYPHUS")
        self.assertEqual(banner(150, 6, False), "SISYPHUS")
        self.assertEqual(banner(4, 6, False), "S")
        self.assertEqual(banner(0, 0, False), "")

    def test_lettering_uses_the_full_gold_gradient_with_per_line_resets(self):
        from sisyphus.tui import banner

        # Equal steps from (255,241,145) to (255,177,25).
        colors = ["241;145", "225;115", "209;85", "193;55", "177;25"]
        expected = [f"\x1b[38;2;255;{rgb}m{line}\x1b[0m"
                    for rgb, line in zip(colors, LETTERS)]
        self.assertEqual(banner(80, 24, True).splitlines(), expected)
        self.assertEqual(banner(12, 24, True), "\x1b[38;2;255;241;145mSISYPHUS\x1b[0m")

    def test_no_wrapped_banner_at_intermediate_widths(self):
        from sisyphus.tui import banner

        for width in range(1, 161):
            text = banner(width, 60, False)
            self.assertTrue(text.isascii())
            self.assertNotIn("\x1b", text)
            self.assertLessEqual(max(map(len, text.splitlines())), width)


class TuiTests(unittest.TestCase):
    def test_redirected_prompt_has_no_controls_and_preserves_the_mode_and_errors(self):
        with patch.dict(os.environ, {"COLUMNS": "35", "LINES": "24", "TERM": "xterm"}):
            result = run_sisyphus("tui", data=b":help\n:mode match\n[\ncat\n:quit\n")
        self.assertEqual(result.returncode, 0)
        self.assertTrue(result.stdout.startswith("SISYPHUS\n"))
        self.assertNotIn("\x1b", result.stdout + result.stderr)
        self.assertIn("mode      match", result.stdout)
        # cat in match mode has one path per string: LINEAR (theory section 6).
        self.assertIn("verdict   LINEAR", result.stdout)
        self.assertIn("unterminated character set", result.stderr)

    def test_tui_takes_no_patterns_or_check_options(self):
        for extra in ("cat", "--json", "--stdin"):
            result = run_sisyphus("tui", extra)
            self.assertEqual(result.returncode, 2)
            self.assertIn("usage: python -m sisyphus tui", result.stderr)
            self.assertEqual(result.stdout, "")

    def screen(self, env, available=True, interrupt=False):
        from sisyphus import tui

        out = io.StringIO()
        out.isatty = lambda: True
        with redirect_stdout(out), redirect_stderr(io.StringIO()), \
                patch.dict(os.environ, {"TERM": "xterm", "NO_COLOR": "", **env}), \
                patch.object(sys, "stdin") as stream, \
                patch.object(tui, "enable_terminal", return_value=available) as enable, \
                patch.object(tui, "restore_terminal") as restore:
            if interrupt:
                stream.buffer.readline.side_effect = KeyboardInterrupt
            else:
                stream.buffer.readline.return_value = b":quit\n"
            self.assertEqual(cli.main(["tui"]), 0)
        return out.getvalue(), enable, restore

    def test_no_color_or_dumb_terminal_never_switches_screens(self):
        for env in ({"NO_COLOR": "1"}, {"TERM": "dumb"}):
            text, enable, restore = self.screen(env)
            self.assertNotIn("\x1b", text)
            enable.assert_not_called()
            restore.assert_not_called()

    def test_console_mode_refusal_falls_back_to_plain_text(self):
        text, enable, restore = self.screen({}, available=None)
        self.assertNotIn("\x1b", text)
        enable.assert_called_once()
        restore.assert_not_called()

    def test_quit_and_interrupt_restore_the_original_screen_and_mode(self):
        for interrupt in (False, True):
            text, enable, restore = self.screen({}, available=17, interrupt=interrupt)
            self.assertTrue(text.startswith("\x1b[?1049h\x1b[2J\x1b[H"))
            self.assertIn("\x1b[38;2;255;", text)
            self.assertTrue(text.rstrip().endswith("\x1b[?1049l"))
            enable.assert_called_once()
            restore.assert_called_once_with(17)
