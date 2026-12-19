"""Raw pattern input preserves every character except one final line ending.

The 10,000 character limit comes from docs/02 section 9. A UTF-8 code point
needs at most four bytes, so even the largest valid file plus CRLF fits in
40,002 bytes. The reader may look one byte further to distinguish a longer file.
"""

from __future__ import annotations

import io
import unittest

from sisyphus.errors import TooLarge, UsageError
from sisyphus.pattern_input import read_pattern


class PatternInputTests(unittest.TestCase):
    def test_empty_stream_is_an_empty_pattern_except_at_the_prompt(self):
        self.assertEqual(read_pattern(io.BytesIO()), "")
        self.assertIsNone(read_pattern(io.BytesIO(), one_line=True))

    def test_only_one_line_ending_is_removed(self):
        for ending in (b"\n", b"\r\n", b"\r", b""):
            with self.subTest(ending=ending):
                raw = b"  \\t\r\nline two\n\t \x00" + ending
                self.assertEqual(read_pattern(io.BytesIO(raw)), "  \\t\r\nline two\n\t \0")
        self.assertEqual(read_pattern(io.BytesIO(b"\n\n")), "\n")
        self.assertEqual(read_pattern(io.BytesIO(b"q\r\n\r\n")), "q\r\n")

    def test_prompt_reads_one_raw_line_including_an_empty_or_unterminated_one(self):
        stream = io.BytesIO(b"\n\\t  \r\n final")
        for expected in ("", r"\t  ", " final", None):
            self.assertEqual(read_pattern(stream, one_line=True), expected)

    def test_utf8_bom_and_unicode_line_separator_are_pattern_characters(self):
        pattern = "\ufeffcafe\u0301\u2028"
        self.assertEqual(read_pattern(io.BytesIO(pattern.encode("utf-8"))), pattern)

    def test_malformed_utf8_counts_bytes_from_zero_even_after_multibyte_input(self):
        for bad in (b"\xff", b"\xe2\x82", b"\xed\xa0\x80", b"\xc0\x80"):
            with self.subTest(bad=bad):
                raw = "\U0001f33f\n".encode("utf-8") + bad
                with self.assertRaisesRegex(UsageError, "^input is not valid UTF-8 at byte 5$"):
                    read_pattern(io.BytesIO(raw))

    def test_a_bad_prompt_line_does_not_lose_the_next_one(self):
        stream = io.BytesIO(b"\xff\nok\n")
        with self.assertRaises(UsageError):
            read_pattern(stream, one_line=True)
        self.assertEqual(read_pattern(stream, one_line=True), "ok")

    def test_last_permitted_character_may_be_four_bytes(self):
        for count in (9999, 10000):
            for ending in (b"", b"\n", b"\r\n"):
                with self.subTest(count=count, ending=ending):
                    pattern = "\U00010000" * count
                    self.assertEqual(
                        read_pattern(io.BytesIO(pattern.encode("utf-8") + ending)), pattern
                    )

    def test_extra_character_is_not_dropped_to_make_room_for_a_newline(self):
        for char in ("a", "\U0010ffff"):
            for ending in (b"", b"\r\n"):
                with self.subTest(char=char, ending=ending):
                    raw = (char * 10001).encode("utf-8") + ending
                    with self.assertRaises(TooLarge) as raised:
                        read_pattern(io.BytesIO(raw))
                    self.assertEqual(raised.exception.limit, "pattern length")
                    self.assertIn("10,001", str(raised.exception))

    def test_five_megabytes_are_rejected_after_one_bounded_read(self):
        for prompt in (False, True):
            with self.subTest(prompt=prompt):
                stream = io.BytesIO(b"a" * 5_000_000)
                with self.assertRaises(TooLarge) as raised:
                    read_pattern(stream, one_line=prompt)
                self.assertLessEqual(stream.tell(), 40_003)
                self.assertIn("at least 10,001", raised.exception.message)

    def test_partial_utf8_character_at_the_read_ceiling_is_a_size_error(self):
        stream = io.BytesIO("\U00010000".encode("utf-8") * 10001)
        with self.assertRaises(TooLarge):
            read_pattern(stream)

    def test_read_error_is_a_clean_input_error(self):
        class Unreadable(io.BytesIO):
            def read(self, size=-1):
                raise OSError("read failed")

        with self.assertRaises(UsageError):
            read_pattern(Unreadable())
