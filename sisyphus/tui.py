"""The banner fits the screen, and every terminal change has a matching restore."""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import sys
from typing import Iterator, Optional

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


def banner(columns: int, rows: int, color: bool) -> str:
    """Reserve four rows for the prompt. Never split a glyph across lines."""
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
        steps = max(1, len(lines) - 1)
        for index, line in enumerate(lines):
            green = 241 - 64 * index // steps
            blue = 145 - 120 * index // steps
            if line:
                lines[index] = f"\x1b[38;2;255;{green};{blue}m{line}\x1b[0m"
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
def screen() -> Iterator[bool]:
    """Switch to a temporary screen only when control sequences are welcome."""
    mode = None
    if sys.stdout.isatty() and not os.environ.get("NO_COLOR") and os.getenv("TERM") != "dumb":
        mode = enable_terminal()
    try:
        if mode is not None:
            sys.stdout.write("\x1b[?1049h\x1b[2J\x1b[H")
        size = shutil.get_terminal_size()
        print(banner(size.columns, size.lines, mode is not None))
        yield mode is not None
    finally:
        if mode is not None:
            try:
                print("\x1b[?1049l", end="", flush=True)
            finally:
                restore_terminal(mode)
