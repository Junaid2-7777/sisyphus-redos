"""Serve a fixed local page and one bounded text request per inspection.

No directory listing, file parameters, cookies or request logs. Only the page
served by this process may send a pattern. The server never executes a regex.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import platform
import re
import warnings
from pathlib import Path
from threading import Lock
from typing import Callable

from sisyphus import limits

_ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}
_FOLDER = Path(__file__).resolve().with_name("web")
_POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
    "img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


def host_syntax(pattern: str) -> dict:
    """Report the local compiler's answer without matching any subject."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            re.compile(pattern)
        except re.error:
            compiled = False
        except (OverflowError, ValueError, RecursionError):
            compiled = None
        else:
            compiled = True
    return {"version": platform.python_version(), "compiled": compiled}


def create_server(inspect_pattern: Callable[[str], dict]) -> ThreadingHTTPServer:
    """Bind a fresh IPv4 loopback port, leaving lifetime to the caller."""
    # Browsers can open speculative connections. Service those independently,
    # but keep at most one parser and compiler active at a time.
    compiling = Lock()

    class Handler(BaseHTTPRequestHandler):
        def handle(self) -> None:
            try:
                super().handle()
            except ConnectionError:
                pass  # A tab can close while either side is still streaming.

        def log_message(self, format, *args):
            pass

        def _reply(self, status: int, data: bytes, media: str = "text/plain") -> None:
            self.send_response_only(status)
            self.send_header("Content-Type", media + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Security-Policy", _POLICY)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(data)

        def send_error(self, code, message=None, explain=None):
            self._reply(code, b"Invalid request")

        def _local(self) -> bool:
            address = f"127.0.0.1:{self.server.server_port}"
            if self.headers.get_all("Host") != [address]:
                return False
            return self.command == "GET" or self.headers.get_all("Origin") == ["http://" + address]

        def do_GET(self) -> None:
            if not self._local():
                self._reply(403, b"Open the printed local address")
                return
            if self.path not in _ASSETS:
                self._reply(404, b"Not found")
                return
            name, media = _ASSETS[self.path]
            try:
                data = (_FOLDER / name).read_bytes()
            except OSError:
                self._reply(500, b"Missing playground asset")
                return
            self._reply(200, data, media)

        def do_POST(self) -> None:
            if not self._local():
                self._reply(403, b"Use the local playground tab")
                return
            if self.path != "/inspect":
                self._reply(404, b"Not found")
                return
            if self.headers.get_content_type() != "text/plain":
                self._reply(415, b"Expected plain text")
                return
            lengths = self.headers.get_all("Content-Length", [])
            if (len(lengths) != 1 or "Transfer-Encoding" in self.headers
                    or not lengths[0].isascii() or not lengths[0].isdecimal()):
                self._reply(400, b"Expected a byte length")
                return
            ceiling = 4 * limits.MAX_PATTERN_LENGTH
            if len(lengths[0]) > len(str(ceiling)) or int(lengths[0]) > ceiling:
                self._reply(413, b"Pattern exceeds the byte limit")
                return
            size = int(lengths[0])
            raw = self.rfile.read(size)
            if len(raw) != size:
                self._reply(400, b"Incomplete request")
                return
            try:
                pattern = raw.decode("utf-8")
            except UnicodeDecodeError:
                self._reply(400, b"Expected UTF-8")
                return
            try:
                with compiling:
                    payload = json.dumps(inspect_pattern(pattern), ensure_ascii=True)
            except Exception:
                self._reply(500, b"Could not inspect the pattern")
                return
            self._reply(200, payload.encode("ascii"), "application/json")

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)
