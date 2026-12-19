"""Command line: the only module that turns errors into messages and exit codes.

Every other module raises ``SisyphusError`` subclasses and returns values. Keeping the
translation to text and exit codes in one place is what lets a test assert that no
traceback ever reaches the user.
"""

from __future__ import annotations

import argparse
import platform
import sys
from typing import Sequence

from sisyphus import __version__, report
from sisyphus.errors import PatternError, UsageError, escape_for_display, render_error
from sisyphus.parser import parse
from sisyphus.pattern_input import InputTooLarge, InvalidUTF8, read_pattern
from sisyphus.program import build_program
from sisyphus.verdict import EXPONENTIAL, LINEAR, POLYNOMIAL, REJECTED, UNPROVEN, Verdict

EXIT_USAGE = 2
MODES = ("search", "match", "fullmatch")
MODE_HELP = ":mode " + "|".join(MODES)


def exit_code(outcome: str, fail_on: str = "polynomial") -> int:
    """An inconclusive result stays distinct at either severity threshold."""
    if outcome == REJECTED:
        return EXIT_USAGE
    if outcome == UNPROVEN:
        return 3
    if outcome == LINEAR:
        return 0
    if outcome == EXPONENTIAL:
        return 1
    if outcome == POLYNOMIAL:
        return 1 if fail_on == "polynomial" else 0
    raise ValueError("unknown outcome")


class _ArgumentParser(argparse.ArgumentParser):
    """argparse exits with code 2 on usage errors already; this keeps the message to
    one line plus usage, as the spec asks, instead of argparse's default layout."""

    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        sys.stderr.write("error: %s\n" % message)
        sys.exit(EXIT_USAGE)


def _build_parser() -> argparse.ArgumentParser:
    parser = _ArgumentParser(
        prog="python -m sisyphus",
        description="Decide whether a Python regex can be forced into catastrophic "
        "backtracking.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="sisyphus %s (Python %s)" % (__version__, platform.python_version()),
    )
    return parser


def _validate(pattern: str, flags: str, mode: str) -> Verdict:
    """Check syntax and exact program size. Neither establishes a cost bound."""
    try:
        build_program(parse(pattern, flags))
    except PatternError as error:
        return Verdict(pattern, mode, flags, REJECTED, error=error)
    return Verdict(
        pattern, mode, flags, UNPROVEN,
        reason="Syntax and size checks passed. Performance was not evaluated.",
    )


def _diagnostic(error: UsageError) -> None:
    print("error: " + escape_for_display(error.message)[0], file=sys.stderr)


def _prompt() -> int:
    mode = "search"
    print(f"sisyphus {__version__}  (type a regex, or :help, {MODE_HELP}, :quit)")
    # Each event is a separate bounded request. Never consume a second line
    # to finish a pattern rejected on the first.
    while True:
        print("pattern> ", end="", flush=True)
        try:
            line = read_pattern(sys.stdin.buffer, one_line=True)
        except InputTooLarge as error:
            print(render_error(error, ""), file=sys.stderr)
            if error.pattern is None:
                # A partial line cannot be safely resumed as a new pattern.
                return EXIT_USAGE
            continue
        except InvalidUTF8 as error:
            _diagnostic(error)
            continue
        if line is None or line == ":quit":
            return 0
        if line == ":help":
            print("Enter a raw pattern to check its syntax and size.")
            print(f"{MODE_HELP}   select a mode (current: {mode})")
            print(":quit                     leave the prompt")
        elif line == ":mode" or line.startswith((":mode ", ":mode\t")):
            requested = line[5:].strip()
            if requested in MODES:
                mode = requested
                print("Mode set to " + mode)
            else:
                _diagnostic(UsageError("use " + MODE_HELP))
        else:
            result = _validate(line, "", mode)
            print(report.render_text(result), file=sys.stderr if result.error else sys.stdout)


def main(argv: Sequence[str]) -> int:
    if argv:
        _build_parser().parse_args(list(argv))
        return EXIT_USAGE
    try:
        return _prompt()
    except KeyboardInterrupt:
        print()
        return 0
    except UsageError as error:
        _diagnostic(error)
        return EXIT_USAGE
