"""Read a bounded UTF-8 pattern without translating embedded line endings.

The prompt consumes one line per request. A file or standard input supplies one
whole pattern, which can span lines. Only the prompt distinguishes EOF from "".
"""

from __future__ import annotations

from typing import BinaryIO, Optional

from sisyphus import limits
from sisyphus.errors import TooLarge, UsageError


class InputTooLarge(TooLarge):
    """A missing pattern means the reader stopped before the end of the input."""

    def __init__(self, pattern: Optional[str]) -> None:
        self.pattern = pattern
        maximum = limits.MAX_PATTERN_LENGTH
        super().__init__(
            limits.LIMIT_NAMES["MAX_PATTERN_LENGTH"],
            maximum + 1 if pattern is None else len(pattern),
            maximum,
            at_least=pattern is None,
        )


class InvalidUTF8(UsageError):
    """The prompt can recover because it already consumed the entire bad line."""


def read_pattern(stream: BinaryIO, *, one_line: bool = False) -> Optional[str]:
    """Return the decoded pattern, or None at the end of a prompt session."""
    # Four bytes per code point, room for CRLF, and one byte to detect overflow.
    # Check before decoding, as the last byte may split a multibyte character.
    bound = 4 * limits.MAX_PATTERN_LENGTH + 3
    try:
        data = stream.readline(bound) if one_line else stream.read(bound)
    except (OSError, ValueError) as error:
        raise UsageError("cannot read input: %s" % error) from error
    if len(data) == bound:
        raise InputTooLarge(None)
    if one_line and not data:
        return None
    try:
        pattern = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise InvalidUTF8("input is not valid UTF-8 at byte %d" % error.start) from error
    if pattern.endswith("\r\n"):
        pattern = pattern[:-2]
    elif pattern.endswith(("\r", "\n")):
        pattern = pattern[:-1]
    if len(pattern) > limits.MAX_PATTERN_LENGTH:
        raise InputTooLarge(pattern)
    return pattern
