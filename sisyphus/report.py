"""Render a supplied result without reclassifying it or running a pattern.

Text is safe on an ASCII console. JSON escapes the original strings once and
reports offsets into the original input. Neither format prints generated inputs.
"""

from __future__ import annotations

import json
from typing import Optional

from sisyphus import __version__
from sisyphus.errors import error_to_json, escape_for_display, render_error
from sisyphus.pattern_input import InputTooLarge
from sisyphus.verdict import Verdict


def _display(value: str) -> str:
    return escape_for_display(value)[0]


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


def render_text(result: Verdict, *, color: bool = False, confirmation=None) -> str:
    """Return the human-readable report without a trailing newline."""
    if result.error is not None:
        return render_error(result.error, result.pattern)

    lines = [
        "pattern   " + (_display(result.pattern) or "''"),
        "mode      " + result.mode,
    ]
    if result.flags:
        lines.append("flags     " + result.flags)
    label = result.outcome
    if color:
        label = "\x1b[1;36m" + label + "\x1b[0m"
    lines.append("verdict   " + label)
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
    return json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
