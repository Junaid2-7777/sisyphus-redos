"""The command line, run as a child process exactly as a judge would run it."""

from __future__ import annotations

import os
import platform
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def run_sisyphus(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "sisyphus", *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


class VersionTests(unittest.TestCase):
    def test_version_names_tool_and_python_and_exits_zero(self):
        from sisyphus import __version__

        result = run_sisyphus("--version")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(
            result.stdout.strip(),
            "sisyphus %s (Python %s)" % (__version__, platform.python_version()),
        )

    def test_version_matches_pyproject(self):
        from sisyphus import __version__

        with open(os.path.join(REPO_ROOT, "pyproject.toml"), encoding="utf-8") as f:
            self.assertIn('version = "%s"' % __version__, f.read())


class UsageErrorTests(unittest.TestCase):
    def test_no_command_is_a_usage_error_with_exit_code_2(self):
        result = run_sisyphus()
        self.assertEqual(result.returncode, 2)
        self.assertIn("error:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_unknown_option_is_a_usage_error_with_exit_code_2(self):
        result = run_sisyphus("--no-such-option")
        self.assertEqual(result.returncode, 2)
        self.assertIn("error:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
