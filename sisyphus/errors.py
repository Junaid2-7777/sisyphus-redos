"""Error types, their JSON form, and the text a user sees when a pattern is rejected.

Invariant: every rejection carries a kind, a message and, when known, a position, and
the rendered text is pure ASCII, so it prints on a Windows console with a legacy code
page and the caret always sits under the character the position names.

Choices made where docs/03-regex-dialect.md section 5 is silent:

- ``render_error`` returns lines joined by ``"\\n"`` with no trailing newline; the
  caller adds one when it writes.
- The first line is escaped like the pattern, because a message can quote pattern text
  (``bad character range \\xe9-a``). ``str(err)`` and ``error_to_json`` keep the raw
  message; JSON does its own escaping.
- Printable ASCII, backslash included, is shown as is. So ``\\x00`` in the echo can mean
  a NUL or the four characters a user typed; the caret is still right either way.
- "Longer than 200 characters" counts original characters, not displayed columns. The
  60-character window holds the 30 characters before the position, the character at
  it and the 29 after; near either end it slides inward so it still holds 60.
- An error with no position prints no echo and no caret, whatever its kind.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

_LONG_PATTERN = 200
_WINDOW = 60
_WINDOW_BEFORE = 30
_ELLIPSIS = "..."

_SHORT_ESCAPES = {"\t": "\\t", "\n": "\\n", "\r": "\\r"}

# What the hint line says Sisyphus does not analyse, per feature name in
# docs/03-regex-dialect.md section 4. Unknown names are shown as they are.
_FEATURE_PHRASES = {
    "backreference": "backreferences",
    "lookahead": "lookahead assertions",
    "lookbehind": "lookbehind assertions",
    "conditional group": "conditional groups",
    "possessive quantifier": "possessive quantifiers",
    "atomic group": "atomic groups",
    "IGNORECASE flag": "case-insensitive matching",
    "scoped flags": "scoped flags",
    "bytes pattern": "bytes patterns",
    # The one rejected feature with a drop-in replacement, so the hint names it.
    "\\z escape": "the \\z escape. Write \\Z instead",
}


class SisyphusError(Exception):
    """Base of every error the program raises on purpose. Anything else is a bug."""


class PatternError(SisyphusError):
    """A pattern Sisyphus will not analyse. ``position`` is a zero-based offset into
    the pattern and may equal its length, meaning one past the end."""

    def __init__(
        self,
        kind: str,
        message: str,
        position: Optional[int],
        feature: Optional[str] = None,
        limit: Optional[str] = None,
    ) -> None:
        self.kind = kind
        self.message = message
        self.position = position
        self.feature = feature
        self.limit = limit
        super().__init__(message)

    def __str__(self) -> str:
        return "%s: %s" % (self.kind.replace("_", " "), self.message)


class RegexSyntaxError(PatternError):
    def __init__(self, message: str, position: Optional[int]) -> None:
        super().__init__("syntax", message, position)


class UnsupportedFeature(PatternError):
    def __init__(self, feature: str, position: Optional[int]) -> None:
        super().__init__("unsupported", feature, position, feature=feature)


class TooLarge(PatternError):
    def __init__(
        self, limit: str, value: int, maximum: int, position: Optional[int] = None,
        *, at_least: bool = False,
    ) -> None:
        message = "%s is %s, the limit is %s" % (
            limit,
            ("at least " if at_least else "") + format(value, ","),
            format(maximum, ","),
        )
        super().__init__("too_large", message, position, limit=limit)


class AnalysisBudgetExceeded(SisyphusError):
    """The analysis hit one of its work limits on a pattern that was itself within
    limits. This is not a rejection: the outcome is UNPROVEN with the reason "analysis
    budget", never LINEAR (docs/02-product-spec.md section 9). ``value`` is the count
    reached when the analysis stopped, so it is more than ``maximum``."""

    def __init__(self, limit: str, value: int, maximum: int) -> None:
        self.limit = limit
        self.value = value
        self.maximum = maximum
        super().__init__(
            "analysis budget: %s reached %s, the limit is %s"
            % (limit, format(value, ","), format(maximum, ","))
        )


class UsageError(SisyphusError):
    """The command line was used wrongly; not a problem with any pattern."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


def error_to_json(err: PatternError) -> Dict[str, object]:
    # Key order is part of the frozen JSON schema (docs/02-product-spec.md section 8).
    return {
        "kind": err.kind,
        "message": err.message,
        "position": err.position,
        "feature": err.feature,
        "limit": err.limit,
    }


def _escape_char(char: str) -> str:
    code = ord(char)
    if 0x20 <= code <= 0x7E:
        return char
    if char in _SHORT_ESCAPES:
        return _SHORT_ESCAPES[char]
    if code < 0x100:
        return "\\x%02x" % code
    # Lone surrogates land here too: ord() accepts them, and the result is ASCII.
    if code < 0x10000:
        return "\\u%04x" % code
    return "\\U%08x" % code


def escape_for_display(text: str) -> Tuple[str, List[int]]:
    """Return ``text`` as ASCII, and the display column where each character starts.

    The column list has ``len(text) + 1`` entries; the last is the total width, so a
    caret can point one past the end.
    """
    pieces = []
    columns = []
    column = 0
    for char in text:
        columns.append(column)
        piece = _escape_char(char)
        pieces.append(piece)
        column += len(piece)
    columns.append(column)
    return "".join(pieces), columns


def _window(pattern: str, position: int) -> Tuple[str, int]:
    """Return the echo text and the caret column for ``position`` in ``pattern``."""
    if len(pattern) <= _LONG_PATTERN:
        shown, columns = escape_for_display(pattern)
        return shown, columns[position]
    start = max(0, min(position - _WINDOW_BEFORE, len(pattern) - _WINDOW))
    end = start + _WINDOW
    shown, columns = escape_for_display(pattern[start:end])
    lead = _ELLIPSIS if start > 0 else ""
    tail = _ELLIPSIS if end < len(pattern) else ""
    return lead + shown + tail, len(lead) + columns[position - start]


def render_error(err: PatternError, pattern: str) -> str:
    """The text written to standard error for a rejected pattern, without a final
    newline. ``err.position``, when set, must be between 0 and ``len(pattern)``."""
    message, _ = escape_for_display(str(err))
    lines = ["error: " + message]
    if err.position is not None:
        echo, caret_column = _window(pattern, err.position)
        lines.append("  " + echo)
        lines.append("  " + " " * caret_column + "^ position %d" % err.position)
    if err.kind == "unsupported":
        feature = err.feature if err.feature is not None else err.message
        phrase, _ = escape_for_display(_FEATURE_PHRASES.get(feature, feature))
        lines.append(
            '  Sisyphus does not analyse %s. See "Limits" in the README.' % phrase
        )
    return "\n".join(lines)
