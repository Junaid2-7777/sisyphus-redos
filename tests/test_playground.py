"""The local page sees exact source spans and cannot widen the CLI dialect."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import http.client
import io
import json
import platform
import re
import threading
import unittest
from unittest.mock import patch

from sisyphus import cli


class InspectionTests(unittest.TestCase):
    def test_hand_compiled_group_uses_original_character_offsets(self):
        # docs/05 section 4.3. Capture 1 saves slots 0 and 1. The middle
        # character is one Python character but two JavaScript code units.
        data = cli.inspect_pattern("(A\U0001f600)")
        self.assertIsNone(data["error"])
        self.assertEqual(data["flags"], "")
        self.assertEqual(data["nodes"], [
            {"depth": 0, "start": 0, "end": 4, "label": "Capture 1"},
            {"depth": 1, "start": 1, "end": 3, "label": "Sequence"},
            {"depth": 2, "start": 1, "end": 2, "label": "Char 'A'"},
            {"depth": 2, "start": 2, "end": 3, "label": r"Char '\U0001f600'"},
        ])
        self.assertEqual(data["program"], [
            "SAVE 0", "CHAR 'A'", r"CHAR '\U0001f600'", "SAVE 1", "MATCH",
        ])

    def test_empty_syntax_error_and_limits(self):
        self.assertEqual(cli.inspect_pattern("")["program"], ["MATCH"])
        self.assertEqual(cli.inspect_pattern("(?ma)^a")["flags"], "am")
        for text, kind, limit in (("a|*b", "syntax", None), ("x" * 10001, "too_large", "pattern length"),
                                  ("a?" * 4000, "too_large", "program size")):
            with self.subTest(kind=kind, limit=limit):
                data = cli.inspect_pattern(text)
                self.assertEqual(data["error"]["kind"], kind)
                self.assertEqual(data["error"]["limit"], limit)
                self.assertNotIn("nodes", data)
                self.assertNotIn("program", data)
        self.assertIn("^ position 2", cli.inspect_pattern("a|*b")["diagnostic"])

    def test_host_syntax_comparison_preserves_all_four_dialect_rejections(self):
        # Ask this interpreter. Supported syntax differs across the CI matrix.
        for pattern, label in (("(?i)ab", "IGNORECASE flag"), ("(?m:a)", "scoped flags"),
                               ("(?>ab)", "atomic group"), ("a++", "possessive quantifier")):
            with self.subTest(label=label):
                try:
                    re.compile(pattern)
                except re.error:
                    expected = False
                else:
                    expected = True
                data = cli.inspect_pattern(pattern)
                self.assertEqual(data["error"]["kind"], "unsupported")
                self.assertEqual(data["error"]["feature"], label)
                self.assertEqual(data["reference"]["version"], platform.python_version())
                self.assertIs(data["reference"]["compiled"], expected)
                self.assertNotIn("program", data)

    def test_editor_preserves_a_trailing_newline(self):
        original = cli.inspect_pattern("ab\n")
        self.assertEqual(original["program"], ["CHAR 'a'", "CHAR 'b'", r"CHAR '\n'", "MATCH"])
        self.assertIsNone(original["error"])


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from sisyphus.playground import create_server
        cls.server = create_server(cli.inspect_pattern)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.origin = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()

    def request(self, path, body=None, **headers):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=20)
        try:
            if body is not None:
                headers.setdefault("Origin", self.origin)
                headers.setdefault("Content-Type", "text/plain;charset=UTF-8")
            connection.request("GET" if body is None else "POST", path, body, headers)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def test_only_the_three_embedded_assets_are_served(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        for path, media in (("/", "text/html"), ("/style.css", "text/css"),
                            ("/app.js", "text/javascript")):
            status, headers, data = self.request(path)
            self.assertEqual(status, 200)
            self.assertTrue(headers["Content-Type"].startswith(media))
            self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
            self.assertIn("connect-src 'self'", headers["Content-Security-Policy"])
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertNotIn(b"https://", data)
        for path in ("/README.md", "/docs/", "/inspect", "/?pattern=x"):
            self.assertEqual(self.request(path)[0], 404)

    def test_requests_preserve_bytes_and_escape_control_characters(self):
        for raw, expected in ((b"", "MATCH"), (b"a\n", r"CHAR '\n'"),
                              ("\U0001f600".encode(), r"CHAR '\U0001f600'")):
            status, headers, data = self.request("/inspect", raw)
            self.assertEqual(status, 200)
            self.assertTrue(headers["Content-Type"].startswith("application/json"))
            self.assertTrue(data.isascii())
            self.assertIn(expected, json.loads(data)["program"])
        response = json.loads(self.request("/inspect", b"a|*b")[2])
        self.assertEqual(response["error"]["position"], 2)

    def test_rejects_oversize_invalid_and_foreign_requests_before_inspection(self):
        self.assertEqual(self.request("/inspect", b"\xff")[0], 400)
        self.assertEqual(self.request("/inspect", b"a" * 40001)[0], 413)
        self.assertEqual(self.request("/inspect", b"x", Origin="null")[0], 403)
        self.assertEqual(self.request("/", Host="example.invalid")[0], 403)
        self.assertEqual(self.request("/inspect", b"x", **{"Content-Type": "application/json"})[0], 415)
        self.assertEqual(self.request("/inspect", b"x", **{"Content-Length": "-1"})[0], 400)
        self.assertEqual(self.request("/other", b"x")[0], 404)
        self.assertEqual(self.request("/inspect", b"x")[0], 200)

    def test_assets_use_text_nodes_and_keyboard_accessible_controls(self):
        page = self.request("/")[2].decode()
        script = self.request("/app.js")[2].decode()
        self.assertIn('for="pattern"', page)
        self.assertIn('id="inspect"', page)
        self.assertIn('aria-live="polite"', page)
        self.assertNotIn("innerHTML", script)
        self.assertIn("setSelectionRange", script)
        self.assertIn("textContent", script)

    def test_long_patterns_do_not_share_space_with_the_editor_decoration(self):
        # The initial drawing crossed the first line of a 104-character
        # pattern on desktop. Only short single-line text may show it.
        script = self.request("/app.js")[2].decode()
        self.assertIn('byId("hill").hidden', script)
        self.assertIn("input.value.length > 24", script)

    def test_10001_characters_cannot_look_like_an_exact_limit_input(self):
        # The editor stops counting at 10,000. Compare its final UTF-16
        # offset with the original input, since the capped count cannot grow.
        script = self.request("/app.js")[2].decode()
        self.assertIn("offsets[offsets.length - 1] < input.value.length", script)
        status, _, data = self.request("/inspect", b"a" * 10001)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["error"]["limit"], "pattern length")

    def test_internal_failure_does_not_close_the_connection_with_a_traceback(self):
        with patch("sisyphus.cli.listing", side_effect=RuntimeError("private detail")), \
                redirect_stderr(io.StringIO()) as err:
            status, _, data = self.request("/inspect", b"x")
            self.assertEqual(status, 500)
            self.assertNotIn(b"private detail", data)
            self.assertEqual(err.getvalue(), "")
        self.assertEqual(self.request("/inspect", b"y")[0], 200)

    def test_command_announces_the_bound_address_and_closes_on_interrupt(self):
        with patch("sisyphus.playground.create_server") as factory, \
                redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            server = factory.return_value.__enter__.return_value
            server.server_port = 12345
            server.serve_forever.side_effect = KeyboardInterrupt
            self.assertEqual(cli.main(["playground"]), 0)
            factory.return_value.__exit__.assert_called_once()
            self.assertIn("http://127.0.0.1:12345/", out.getvalue())
            self.assertEqual(err.getvalue(), "")
