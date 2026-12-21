"""The banner fits the screen, and every terminal change has a matching restore."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import sys
from typing import Iterator, Optional

from sisyphus.report import GREEN, SUN, can_encode, gradient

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
        if blocks and lines[-len(_TITLE):] == list(_TITLE):
            wide = columns >= 2 * len(_TITLE[0])
            lettering = ["".join(c * (2 if wide else 1) for c in line).replace("#", "\u2588")
                         for line in _TITLE]
            lines = lines[:-len(_TITLE)] + lettering
        span = max(map(len, lines))
        lines = [gradient(line, GREEN, SUN, span) if line.strip() else line for line in lines]
    return "\n".join(lines)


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
