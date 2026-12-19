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

from sisyphus import __version__
from sisyphus.verdict import EXPONENTIAL, LINEAR, POLYNOMIAL, REJECTED, UNPROVEN

EXIT_USAGE = 2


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


def main(argv: Sequence[str]) -> int:
    parser = _build_parser()
    parser.parse_args(list(argv))
    parser.print_usage(sys.stderr)
    sys.stderr.write("error: no command given\n")
    return EXIT_USAGE
