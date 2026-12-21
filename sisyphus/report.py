"""Render a supplied result without reclassifying it or running a pattern.

Text is safe on an ASCII console. JSON escapes the original strings once and
reports offsets into the original input. Neither format prints generated inputs.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
from typing import Optional, Tuple

from sisyphus import __version__, limits
from sisyphus.errors import error_to_json, escape_for_display, render_error
from sisyphus.pattern_input import InputTooLarge
from sisyphus.verdict import Verdict


def _display(value: str) -> str:
    return escape_for_display(value)[0]


# Colour output only: the palette of the project page. Plain text never uses these.
GREEN = (92, 170, 40)
SUN = (242, 196, 0)
_MUTED = (130, 140, 150)
_BADGES = {
    "LINEAR": ((74, 106, 30), (248, 244, 235)),
    "POLYNOMIAL": (SUN, (20, 38, 58)),
    "EXPONENTIAL": ((179, 38, 30), (255, 255, 255)),
    "UNPROVEN": ((90, 100, 115), (255, 255, 255)),
}
_MEANING = {
    "LINEAR": "proved: matching time grows linearly with the input",
    "POLYNOMIAL": "measured: work grows as a power of the attack length",
    "EXPONENTIAL": "measured: each repeat of the attack multiplies the work",
    "UNPROVEN": "neither proved linear nor measured slow",
}
_BAR_WIDTH = 28


def can_encode(text: str) -> bool:
    """Whether standard output can show these characters; legacy code pages cannot."""
    try:
        text.encode(getattr(sys.stdout, "encoding", None) or "ascii")
    except (UnicodeError, LookupError):
        return False
    return True


def _fg(rgb: Tuple[int, int, int], text: str, bold: bool = False) -> str:
    return "\x1b[%s38;2;%d;%d;%dm%s\x1b[0m" % ("1;" if bold else "", *rgb, text)


def gradient(text: str, start: Tuple[int, int, int], end: Tuple[int, int, int],
             span: Optional[int] = None) -> str:
    """Colour each visible character along a left-to-right blend over ``span`` columns."""
    steps = max(1, (span or len(text)) - 1)
    out = []
    for column, character in enumerate(text):
        if character == " ":
            out.append(character)
            continue
        rgb = tuple(round(a + (b - a) * min(column, steps) / steps) for a, b in zip(start, end))
        out.append("\x1b[38;2;%d;%d;%dm%s" % (*rgb, character))
    return "".join(out) + "\x1b[0m"


_ANSI = re.compile(r"\x1b\[[0-9;]*m")
OLIVE = (74, 106, 30)
_EXIT_MEANING = {"LINEAR": "0  safe", "POLYNOMIAL": "1  vulnerable", "EXPONENTIAL": "1  vulnerable",
                 "UNPROVEN": "3  not decided"}


def visible_len(text: str) -> int:
    return len(_ANSI.sub("", text))


def panel_width() -> int:
    """Panels fill the terminal up to 100 columns, never under 60."""
    return max(60, min(100, shutil.get_terminal_size((100, 24)).columns - 1))


def badge(outcome: str) -> str:
    background, foreground = _BADGES.get(outcome, _BADGES["UNPROVEN"])
    return "\x1b[1;38;2;%d;%d;%d;48;2;%d;%d;%dm %s \x1b[0m" % (*foreground, *background, outcome)


def fit(text: str, width: int) -> str:
    """Shorten plain text to ``width`` columns, marking the cut."""
    return text if len(text) <= width else text[:max(0, width - 3)] + "..."


def box(title: str, rows, width: int, footer: str = "", accent=SUN) -> list:
    """A titled panel. Rows must already fit ``width - 4`` visible columns."""
    fancy = can_encode("\u256d\u2500\u256e\u2502\u2570\u256f")
    tl, h, tr, v, bl, br = (("\u256d", "\u2500", "\u256e", "\u2502", "\u2570", "\u256f") if fancy
                            else ("+", "-", "+", "|", "+", "+"))
    lines = [_fg(_MUTED, tl + h) + " " + _fg(accent, title, bold=True) + " "
             + _fg(_MUTED, h * max(0, width - 5 - len(title)) + tr)]
    for row in rows:
        pad = max(0, width - 4 - visible_len(row))
        lines.append(_fg(_MUTED, v) + " " + row + " " * pad + " " + _fg(_MUTED, v))
    if footer:
        lines.append(_fg(_MUTED, bl + h * max(0, width - 4 - len(footer)) + " ")
                     + _fg(GREEN, footer) + _fg(_MUTED, " " + br))
    else:
        lines.append(_fg(_MUTED, bl + h * (width - 2) + br))
    return lines


def _render_card(result: Verdict, confirmation=None, footer: str = "") -> str:
    """The colour layout: a verdict panel and a panel of measured runs with bars."""
    width = panel_width()
    inner = width - 4
    detail = ""
    if result.degree is not None:
        detail = "degree %d  -  time grows like n^%d" % (result.degree, result.degree)
    elif result.growth_ratio is not None:
        detail = "x%.2f work per repeat of the attack" % result.growth_ratio
    rows = [badge(result.outcome) + "  " + _fg((235, 235, 235), fit(detail, inner - 16), bold=True), ""]

    def row(label: str, value: str, color=None, bold: bool = False) -> None:
        value = fit(value, inner - 10)
        rows.append(_fg(GREEN, label.ljust(9)) + " " + (_fg(color, value, bold) if color else value))

    row("pattern", _display(result.pattern) or "''")
    row("mode", result.mode + ("   flags " + result.flags if result.flags else ""))
    expression = witness_expression(result)
    if expression is not None:
        row("attack", expression, SUN, True)
    row("meaning", _MEANING.get(result.outcome, ""))
    if result.reason:
        row("reason", _display(result.reason))
    if result.note:
        row("note", _display(result.note))
    row("exit", _EXIT_MEANING.get(result.outcome, ""), _MUTED)
    lines = [""] + box("VERDICT", rows, width, footer)
    if result.measurements:
        bar_width = max(8, inner - 33)
        largest = max(point.steps for point in result.measurements) or 1
        block = "\u2588" if can_encode("\u2588") else "#"
        rows = [_fg(GREEN, "%7s %9s %13s  %s" % ("n", "length", "steps", "growth"))]
        for point in result.measurements:
            width_here = max(1, round(bar_width * point.steps / largest))
            bar = gradient(block * width_here, GREEN, SUN, bar_width)
            rows.append(f"{point.n:7,d} {point.length:9,d} {point.steps:13,d}  {bar}")
        total = sum(point.steps for point in result.measurements)
        lines += box("REFERENCE MATCHER", rows, width,
                     "%d runs, %s steps" % (len(result.measurements), format(total, ",")))
    if confirmation is not None:
        lines.extend(_confirmation_lines(confirmation))
    return "\n".join(lines)

def witness_expression(result: Verdict) -> Optional[str]:
    """The attack string as a Python expression in ``n``, ASCII only, or None."""
    candidate = result.candidate
    if candidate is None:
        return None
    parts = []
    if candidate.prefix:
        parts.append(ascii(candidate.prefix))
    parts.append(ascii(candidate.pump) + " * n")
    if candidate.suffix:
        parts.append(ascii(candidate.suffix))
    return " + ".join(parts)


def _witness(result: Verdict) -> Optional[dict]:
    candidate = result.candidate
    if candidate is None:
        return None
    return {
        "prefix": candidate.prefix,
        "pumps": [candidate.pump],
        "bridges": [],
        "suffix": candidate.suffix,
        "python": witness_expression(result),
    }


def _confirmation_json(confirmation) -> Optional[dict]:
    if confirmation is None:
        return None
    return {
        "engine": confirmation.engine,
        "runs": [{"n": run.n, "seconds": run.seconds, "timed_out": run.timed_out}
                 for run in confirmation.runs],
        "reproduced": confirmation.reproduced,
    }


def _confirmation_lines(confirmation) -> list:
    lines = ["", "confirmed on this machine (%s)" % confirmation.engine]
    for run in confirmation.runs:
        timing = "timed out" if run.timed_out else "%.4f s" % run.seconds
        lines.append("  n = %-6d %s" % (run.n, timing))
    lines.append("  reproduced: " + ("yes" if confirmation.reproduced else "no"))
    if not confirmation.reproduced:
        lines.append("  The verdict holds for backtracking matchers in general; this engine")
        lines.append("  did not show the growth within the time allowed.")
    return lines


def render_text(result: Verdict, *, color: bool = False, confirmation=None,
                footer: str = "") -> str:
    """Return the human-readable report without a trailing newline."""
    if result.error is not None:
        return render_error(result.error, result.pattern)
    if color:
        return _render_card(result, confirmation, footer)

    lines = [
        "pattern   " + (_display(result.pattern) or "''"),
        "mode      " + result.mode,
    ]
    if result.flags:
        lines.append("flags     " + result.flags)
    lines.append("verdict   " + result.outcome)
    if result.degree is not None:
        lines.append("growth    degree %d" % result.degree)
    if result.growth_ratio is not None:
        lines.append("growth    ratio %.6g" % result.growth_ratio)
    if result.reason:
        lines.append("reason    " + _display(result.reason))
    if result.note:
        lines.append("note      " + _display(result.note))
    expression = witness_expression(result)
    if expression is not None:
        lines.append("attack    " + expression)
    if result.measurements:
        lines.extend(("", "Reference matcher", "       n       length         steps"))
        for point in result.measurements:
            lines.append(f"{point.n:8,d} {point.length:12,d} {point.steps:13,d}")
    if confirmation is not None:
        lines.extend(_confirmation_lines(confirmation))
    return "\n".join(lines)


def render_json(result: Verdict, confirmation=None) -> str:
    """Preserve the field order of docs/02 section 8 on every outcome."""
    return json.dumps(verdict_data(result, confirmation), ensure_ascii=True, allow_nan=False,
                      separators=(",", ":"))


def verdict_data(result: Verdict, confirmation=None) -> dict:
    """The schema 1 object for one verdict, as a dict in key order."""
    summary = " ".join(text for text in (result.reason, result.note) if text)
    # A result need not carry source positions. Never invent a span from its text.
    explanation = {"summary": summary, "spans": []} if summary else None
    # If a stream was cut off, "" would describe a different, valid pattern.
    pattern = result.error.pattern if isinstance(result.error, InputTooLarge) else result.pattern
    data = {
        "schema_version": 1,
        "tool_version": __version__,
        "pattern": pattern,
        "mode": result.mode,
        "flags": result.flags,
        "outcome": result.outcome,
        "degree": result.degree,
        "growth_ratio": result.growth_ratio,
        "witness": _witness(result),
        "measurements": [
            {"n": point.n, "length": point.length, "steps": point.steps}
            for point in result.measurements
        ],
        "explanation": explanation,
        "error": error_to_json(result.error) if result.error is not None else None,
        "confirmation": _confirmation_json(confirmation),
    }
    return data


SCAN_OUTCOMES = ("EXPONENTIAL", "POLYNOMIAL", "LINEAR", "UNPROVEN", "REJECTED")


def render_scan_text(result) -> str:
    """One line per finding, ``path:line:column``, then a summary table."""
    lines = []
    for finding in result.findings:
        site, verdict = finding.site, finding.verdict
        text = "%s:%d:%d  %s  %s" % (_display(site.path), site.line, site.column,
                                     verdict.outcome, _display(verdict.pattern) or "''")
        if verdict.degree is not None:
            text += "  degree %d" % verdict.degree
        expression = witness_expression(verdict)
        if expression is not None:
            text += "  attack " + expression
        elif verdict.reason and verdict.outcome == "UNPROVEN":
            text += "  (" + _display(verdict.reason) + ")"
        elif verdict.error is not None:
            text += "  (" + _display(str(verdict.error)) + ")"
        lines.append(text)
    for site in result.dynamic:
        lines.append("%s:%d:%d  dynamic, not analysed  %s" % (
            _display(site.path), site.line, site.column, site.call))
    for skipped in result.skipped:
        lines.append("%s  skipped: %s" % (_display(skipped.path), _display(skipped.reason)))
    if result.file_limit_reached:
        lines.append("stopped at the scanned files limit (%d)" % limits.MAX_SCAN_FILES)
    counts = [(outcome, sum(1 for finding in result.findings
                            if finding.verdict.outcome == outcome))
              for outcome in SCAN_OUTCOMES]
    counts += [("dynamic", len(result.dynamic)), ("skipped files", len(result.skipped))]
    lines.append("")
    lines.append("Summary  %d file%s" % (result.files, "" if result.files == 1 else "s"))
    lines.extend("  %-13s %d" % (name, count) for name, count in counts)
    return "\n".join(lines)


def render_scan_json(result) -> str:
    """One object with a ``results`` array; each result is a check object plus its site."""
    def site_data(site) -> dict:
        return {"path": site.path, "line": site.line, "column": site.column, "call": site.call}

    data = {
        "schema_version": 1,
        "tool_version": __version__,
        "results": [dict(site_data(finding.site), **verdict_data(finding.verdict))
                    for finding in result.findings],
        "dynamic": [site_data(site) for site in result.dynamic],
        "skipped": [{"path": item.path, "reason": item.reason} for item in result.skipped],
        "file_limit_reached": result.file_limit_reached,
        "files": result.files,
    }
    return json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
