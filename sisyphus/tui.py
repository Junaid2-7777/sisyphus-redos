"""The banner fits the screen, and every terminal change has a matching restore."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import sys
from typing import Iterator, Optional

from sisyphus import __version__, limits
from sisyphus.report import (GREEN, OLIVE, SUN, badge, box, can_encode, gradient, panel_width,
                             _fg)

# Five columns per glyph. One separator keeps the word readable in 47 columns.
_GLYPHS = {
    "S": (" ####", "#    ", " ### ", "    #", "#### "),
    "I": ("#####", "  #  ", "  #  ", "  #  ", "#####"),
    "Y": ("#   #", " # # ", "  #  ", "  #  ", "  #  "),
    "P": ("#### ", "#   #", "#### ", "#    ", "#    "),
    "H": ("#   #", "#   #", "#####", "#   #", "#   #"),
    "U": ("#   #", "#   #", "#   #", "#   #", " ### "),
}
_WORD = "SISYPHUS"
_TITLE = tuple(" ".join(row).rstrip() for row in zip(*(_GLYPHS[c] for c in _WORD)))
_LOGO = Path(__file__).resolve().parents[1] / "ascii-art.txt"


def banner(columns: int, rows: int, color: bool, blocks: Optional[bool] = None) -> str:
    """Reserve four rows for the prompt. Never split a glyph across lines.

    In colour the lettering is drawn in solid blocks when the console can show them,
    twice as wide when there is room, with a green-to-yellow blend from left to right.
    ``blocks`` overrides the console check, for tests."""
    if columns < 1 or rows < 1:
        return ""
    if columns < 47 or rows < 9:
        lines = [_WORD if columns >= len(_WORD) else "S"]
    else:
        lines = list(_TITLE)
        if columns >= 150 and rows >= 60:
            try:
                # The optional artwork is a fixed asset, never pattern input.
                with _LOGO.open(encoding="ascii") as stream:
                    art = stream.read(50 * 151 + 1).splitlines()
            except (OSError, UnicodeError):
                art = []
            if len(art) == 50 and all(len(line) <= 150 and line.isprintable() for line in art):
                lines = art + [""] + lines

    if color:
        if blocks is None:
            blocks = can_encode("\u2588")
        if blocks and lines[-len(_TITLE):] == list(_TITLE) and columns > len(_TITLE[0]):
            scale = 2 if columns >= 2 * len(_TITLE[0]) + 2 else 1
            return "\n".join(lines[:-len(_TITLE)] + _lettering(scale))
        span = max(map(len, lines))
        lines = [gradient(line, GREEN, SUN, span) if line.strip() else line for line in lines]
    return "\n".join(lines)


def _lettering(scale: int) -> list:
    """Solid block letters with an olive drop shadow one cell down and ``scale`` cells
    right, blended green to yellow from left to right."""
    grid = ["".join(c * scale for c in line) for line in _TITLE]
    width = max(map(len, grid)) + scale
    grid = [line.ljust(width) for line in grid] + [" " * width]
    filled = lambda r, c: 0 <= r < len(_TITLE) and 0 <= c < len(grid[r]) and grid[r][c] == "#"
    out = []
    for r, line in enumerate(grid):
        cells = []
        for c, character in enumerate(line):
            if character == "#":
                share = c / max(1, width - scale - 1)
                rgb = tuple(round(a + (b - a) * min(1.0, share)) for a, b in zip(GREEN, SUN))
                cells.append("\x1b[38;2;%d;%d;%dm\u2588" % rgb)
            elif filled(r - 1, c - scale):
                cells.append("\x1b[38;2;%d;%d;%dm\u2591" % OLIVE)
            else:
                cells.append(" ")
        out.append("".join(cells).rstrip() + "\x1b[0m")
    return out


_EXAMPLES = (
    ("(a+)+$", "EXPONENTIAL", "nested repetition"),
    ("(a|aa)+$", "EXPONENTIAL", "overlapping alternatives"),
    ("\\s+$", "POLYNOMIAL", "trailing-space trim, search mode"),
    ("^\\w+@\\w+\\.com$", "LINEAR", "anchored, unambiguous"),
)


def welcome(mode: str) -> str:
    """The start screen of the colour prompt: what the tool is, the session, examples."""
    width = panel_width()
    muted = (130, 140, 150)
    lines = [
        _fg(GREEN, "ReDoS analysis for Python regular expressions ") + _fg(SUN, "v" + __version__, True),
        _fg(muted, "Proves a regex linear, or builds the input that makes it slow and measures it."),
        _fg(muted, "Source and benchmarks: ") + _fg(GREEN, "github.com/Junaid2-7777/sisyphus-redos"),
        "",
    ]
    session = [
        _fg(GREEN, "mode".ljust(9)) + " " + _fg(SUN, mode, True) + _fg(muted, "   switch with :mode match | fullmatch"),
        _fg(GREEN, "engine".ljust(9)) + " step-counting backtracking matcher, same result on any machine",
        _fg(GREEN, "budget".ljust(9)) + " %s steps per run, %s per pattern" % (
            format(limits.MAX_STEPS_PER_RUN, ","), format(limits.MAX_TOTAL_STEPS, ",")),
        _fg(GREEN, "verdicts".ljust(9)) + " " + badge("LINEAR") + _fg(muted, " proved  ")
        + badge("EXPONENTIAL") + " " + badge("POLYNOMIAL") + _fg(muted, " measured  ")
        + badge("UNPROVEN") + _fg(muted, " neither"),
    ]
    lines += box("SESSION", session, width, "the boulder awaits")
    examples = [_fg(SUN, pattern.ljust(18), True) + badge(outcome) + " " * (12 - len(outcome))
                + _fg(muted, why) for pattern, outcome, why in _EXAMPLES]
    lines += box("TRY THESE", examples, width)
    keys = [(":help", "commands"), (":mode", "search | match | fullmatch"), (":quit", "leave, or Ctrl-C")]
    lines.append(" " + "   ".join(_fg(GREEN, key) + " " + _fg(muted, what) for key, what in keys))
    return "\n".join(lines) + "\n"


def enable_terminal() -> Optional[int]:
    """Return the previous console mode, or None if ANSI is unavailable."""
    if os.name != "nt":
        return 0

    import ctypes
    import msvcrt

    try:
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdout.fileno()))
        kernel = ctypes.windll.kernel32
        mode = ctypes.c_ulong()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return None
        # ENABLE_PROCESSED_OUTPUT and ENABLE_VIRTUAL_TERMINAL_PROCESSING.
        if kernel.SetConsoleMode(handle, mode.value | 0x0005):
            return mode.value
    except (OSError, ValueError):
        pass
    return None


def restore_terminal(mode: int) -> None:
    """Undo only the console changes made for this prompt."""
    if os.name == "nt":
        import ctypes
        import msvcrt

        handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdout.fileno()))
        ctypes.windll.kernel32.SetConsoleMode(handle, mode)


@contextmanager
def screen(alternate: bool = True) -> Iterator[bool]:
    """Switch to a temporary screen only when control sequences are welcome. With
    ``alternate`` False the banner is printed in place and the session stays in the
    scrollback, as for the bare ``sisyphus`` command."""
    mode = None
    if sys.stdout.isatty() and not os.environ.get("NO_COLOR") and os.getenv("TERM") != "dumb":
        mode = enable_terminal()
    try:
        if mode is not None and alternate:
            sys.stdout.write("\x1b[?1049h\x1b[2J\x1b[H")
        size = shutil.get_terminal_size()
        print(banner(size.columns, size.lines, mode is not None))
        yield mode is not None
    finally:
        if mode is not None:
            try:
                if alternate:
                    print("\x1b[?1049l", end="", flush=True)
            finally:
                restore_terminal(mode)
