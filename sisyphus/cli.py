"""Command line: the only module that turns errors into messages and exit codes.

Every other module raises ``SisyphusError`` subclasses and returns values. Keeping the
translation to text and exit codes in one place is what lets a test assert that no
traceback ever reaches the user.
"""

from __future__ import annotations

import argparse
import errno
import os
from pathlib import Path
import platform
import sys
from typing import BinaryIO, NoReturn, Sequence

from sisyphus import __version__, report
from sisyphus.errors import PatternError, UsageError, error_to_json, escape_for_display, render_error
from sisyphus.explain import explain, listing
from sisyphus.parser import ACCEPTED_FLAG_ARGUMENTS, parse
from sisyphus.pattern_input import InputTooLarge, InvalidUTF8, read_pattern
from sisyphus.program import build_program
from sisyphus.verdict import EXPONENTIAL, LINEAR, POLYNOMIAL, REJECTED, UNPROVEN, Verdict, decide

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

    def error(self, message: str) -> NoReturn:
        self.print_usage(sys.stderr)
        _diagnostic(UsageError(message))
        raise SystemExit(EXIT_USAGE)


def _flag_letters(value: str) -> str:
    if set(value) - ACCEPTED_FLAG_ARGUMENTS:
        raise argparse.ArgumentTypeError("unknown letter in %s (expected a, i, m, s, u, x)" % value)
    return value


def _arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser = _ArgumentParser(
        prog="python -m sisyphus",
        allow_abbrev=False,
        description="Check Python regex syntax and size. No arguments opens the prompt.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="sisyphus %s (Python %s)" % (__version__, platform.python_version()),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("tui", allow_abbrev=False, help="open the full-screen prompt")
    commands.add_parser("playground", allow_abbrev=False,
                        help="serve the local browser playground until Ctrl-C")
    scanning = commands.add_parser(
        "scan", allow_abbrev=False, help="check every constant regex in Python files",
        description="Parse Python files (never run them) and check each constant regex.",
    )
    scanning.add_argument("paths", nargs="+", metavar="PATH")
    scanning.add_argument("--json", action="store_true", help="write one schema 1 JSON object")
    scanning.add_argument("--fail-on", choices=("polynomial", "exponential"),
                          default="polynomial")
    scanning.add_argument("--exclude", action="append", default=[], metavar="GLOB",
                          help="skip files and directories matching GLOB (repeatable)")
    scanning.add_argument("--strict", action="store_true",
                          help="exit 3 if anything was unproven, rejected or unreadable")
    listing = commands.add_parser(
        "explain", allow_abbrev=False, help="show the syntax tree and compiled program",
        description="Show the syntax tree and program without running the pattern.",
    )
    listing.add_argument("pattern", metavar="PATTERN", help="use -- before a leading dash")
    check = commands.add_parser(
        "check", allow_abbrev=False, help="validate one pattern",
        description="Supply one pattern. Performance is not evaluated in this build.",
    )
    check.add_argument("pattern", nargs="?", metavar="PATTERN", help="use -- before a leading dash")
    check.add_argument("--stdin", action="count", default=0, help="read one UTF-8 pattern")
    check.add_argument("--pattern-file", action="append", default=[], metavar="FILE",
                       help="read one UTF-8 pattern from FILE")
    check.add_argument("--mode", choices=MODES, default="search", help="default: search")
    check.add_argument("--flags", action="append", default=[], type=_flag_letters,
                       metavar="LETTERS", help="combine a, m, s, u, x in one argument")
    check.add_argument("--json", action="store_true", help="write one schema 1 JSON object")
    check.add_argument("--fail-on", choices=("polynomial", "exponential"), default="polynomial")
    check.add_argument("--max-steps", metavar="N", help="step budget per measurement run (default 500000)")
    check.add_argument("--no-color", action="store_true", help="use plain ASCII output")
    check.add_argument("--confirm", action="store_true",
                       help="also time the attack on this machine's re module")
    # argparse normally reports extra arguments against the top-level
    # parser. Show the usage for the command the caller actually chose.
    options, extra = parser.parse_known_args(argv)
    if extra:
        commands.choices[options.command].error("unrecognized arguments: " + " ".join(extra))
    if options.command != "check":
        return options
    if (options.pattern is not None) + options.stdin + len(options.pattern_file) != 1:
        check.error("give exactly one of PATTERN, --stdin or --pattern-file FILE")
    if len(options.flags) > 1:
        check.error("supply --flags once, with all letters together")
    options.flags = options.flags[0] if options.flags else ""
    if options.max_steps is not None:
        value = options.max_steps
        if not (value.isascii() and value.isdecimal() and value.strip("0")):
            check.error("--max-steps requires a positive integer")
        options.max_steps = int(value)
    return options


def _stdin() -> BinaryIO:
    stream = getattr(sys.stdin, "buffer", None)
    if stream is None:
        raise UsageError("standard input is unavailable")
    return stream


def _pattern(options: argparse.Namespace) -> str:
    if options.pattern is not None:
        return options.pattern
    if options.stdin:
        return read_pattern(_stdin())
    name = options.pattern_file[0]
    path = Path(name)
    try:
        # Refuse device files and named pipes before opening a stream that can block.
        if not path.is_file():
            raise UsageError("cannot read pattern file %s: expected a regular file" % name)
        with path.open("rb") as stream:
            return read_pattern(stream)
    except (OSError, ValueError) as error:
        raise UsageError("cannot read pattern file %s: %s" % (name, error)) from error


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


def _color_terminal() -> bool:
    """A Windows console sets no TERM; it gets colour once ANSI processing is switched on."""
    term = os.environ.get("TERM")
    if term is None and os.name == "nt":
        from sisyphus.tui import enable_terminal

        return enable_terminal() is not None
    return (term or "").startswith(("xterm", "screen", "tmux"))


def _write_result(result: Verdict, as_json: bool = False, no_color: bool = False,
                  confirmation=None, footer: str = "") -> None:
    if as_json:
        print(report.render_json(result, confirmation))
    else:
        color = (
            not no_color and "NO_COLOR" not in os.environ and sys.stdout.isatty()
            and _color_terminal()
        )
        print(report.render_text(result, color=color, confirmation=confirmation, footer=footer),
              file=sys.stderr if result.error else sys.stdout)


def _check(options: argparse.Namespace) -> int:
    try:
        pattern = _pattern(options)
    except InputTooLarge as error:
        result = Verdict(error.pattern or "", options.mode, options.flags, REJECTED, error=error)
    else:
        result = decide(pattern, options.flags, options.mode, options.max_steps)
    confirmation = None
    if options.confirm and result.error is None:
        from sisyphus.confirm import confirm

        confirmation = confirm(result)
    _write_result(result, options.json, options.no_color, confirmation)
    return exit_code(result.outcome, options.fail_on)


def _scan(options: argparse.Namespace) -> int:
    from sisyphus.scan import scan

    result = scan(options.paths, options.exclude)
    for root in result.unreadable_roots:
        _diagnostic(UsageError("cannot read %s: no such file or directory" % root))
    if len(result.unreadable_roots) == len(options.paths):
        return EXIT_USAGE
    print(report.render_scan_json(result) if options.json else report.render_scan_text(result))
    codes = [exit_code(finding.verdict.outcome, options.fail_on) for finding in result.findings]
    if 1 in codes:
        return 1
    if options.strict and (any(code in (EXIT_USAGE, 3) for code in codes) or result.skipped
                           or result.unreadable_roots):
        return 3
    return 0


def _prompt(*, no_color: bool = False) -> int:
    mode = "search"
    styled = not no_color and "NO_COLOR" not in os.environ and sys.stdout.isatty()
    tally = {}
    if styled:
        from sisyphus.tui import welcome

        print(welcome(mode))
    else:
        print(f"sisyphus {__version__}  (type a regex, or :help, {MODE_HELP}, :quit)")
    # Each event is a separate bounded request. Never consume a second line
    # to finish a pattern rejected on the first.
    while True:
        if styled:
            print(f"\x1b[38;2;92;170;40m{mode}\x1b[0m \x1b[1;38;2;242;196;0m>\x1b[0m ",
                  end="", flush=True)
        else:
            print("pattern> ", end="", flush=True)
        try:
            line = read_pattern(_stdin(), one_line=True)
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
            print("Enter a raw pattern to check it.")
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
            result = decide(line, "", mode)
            tally[result.outcome] = tally.get(result.outcome, 0) + 1
            footer = "session: %d checked, %s" % (sum(tally.values()), ", ".join(
                "%d %s" % (count, outcome.lower()) for outcome, count in sorted(tally.items())))
            _write_result(result, no_color=no_color, footer=footer if styled else "")


def inspect_pattern(pattern: str) -> dict:
    """Offer the same listing as explain, with a separate host syntax note."""
    try:
        result = listing(pattern)
    except PatternError as error:
        data = {"error": error_to_json(error), "diagnostic": render_error(error, pattern)}
        if error.feature in ("IGNORECASE flag", "scoped flags", "atomic group",
                             "possessive quantifier"):
            from sisyphus.playground import host_syntax

            data["reference"] = host_syntax(pattern)
        return data
    return {
        "flags": result.flags, "nodes": [node._asdict() for node in result.nodes],
        "program": result.program, "error": None,
    }


def _playground() -> int:
    from sisyphus.playground import create_server

    try:
        with create_server(inspect_pattern) as server:
            print(f"Open http://127.0.0.1:{server.server_port}/ in a browser on this computer.")
            print("Press Ctrl-C here to stop the playground.", flush=True)
            server.serve_forever()
    except OSError as error:
        raise UsageError(f"cannot run local playground: {error}") from error
    return 0


def _run(argv: Sequence[str]) -> int:
    interactive = not argv
    try:
        if not argv:
            # Only a colour-capable console gets the banner; pipes keep the plain prompt.
            if sys.stdout.isatty():
                from sisyphus.tui import screen

                with screen(alternate=False) as color:
                    return _prompt(no_color=not color)
            return _prompt()
        try:
            options = _arguments(argv)
        except SystemExit as exit_request:
            # argparse uses SystemExit for --help and --version as well as errors.
            return exit_request.code
        if options.command == "playground":
            interactive = True
            return _playground()
        if options.command == "tui":
            from sisyphus.tui import screen

            interactive = True
            with screen() as color:
                return _prompt(no_color=not color)
        if options.command == "explain":
            try:
                print(explain(options.pattern))
            except PatternError as error:
                print(render_error(error, options.pattern), file=sys.stderr)
                return EXIT_USAGE
            return 0
        if options.command == "scan":
            return _scan(options)
        return _check(options)
    except KeyboardInterrupt:
        print()
        return 0 if interactive else 130
    except UsageError as error:
        _diagnostic(error)
        return EXIT_USAGE


def main(argv: Sequence[str]) -> int:
    """Flush here so a closed output pipe cannot escape at interpreter shutdown."""
    try:
        status = _run(argv)
        sys.stdout.flush()
        return status
    except OSError as error:
        if isinstance(error, BrokenPipeError) or (os.name == "nt" and error.errno == errno.EINVAL):
            # The buffered stream will try again at shutdown. Give it a sink.
            with open(os.devnull, "wb") as sink:
                os.dup2(sink.fileno(), sys.stdout.fileno())
            return 0
        print("error: cannot write output", file=sys.stderr)
        return EXIT_USAGE
    except Exception:
        print("internal error: please file an issue with Sisyphus", file=sys.stderr)
        return 70


def console() -> None:
    """The ``sisyphus`` command installed from PyPI; ``python -m sisyphus`` also works."""
    sys.exit(main(sys.argv[1:]))
