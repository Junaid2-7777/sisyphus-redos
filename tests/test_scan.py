"""`scan`: docs/02-product-spec.md section 5.3, exit codes section 6.

Expected verdicts come from the textbook corpus: (a+)+$ is EXPONENTIAL in search mode,
(a+)+ is UNPROVEN (open question T1), and \\s+$ is LINEAR under fullmatch (theory
section 6). Lines and columns are counted by hand in the source written below; columns
count characters from 1.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest

from tests.cli_support import run_sisyphus


def write(root: str, name: str, text: str, encoding: str = "utf-8") -> None:
    path = os.path.join(root, *name.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding=encoding, newline="\n") as stream:
        stream.write(text)


class ScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def scan(self, *args: str):
        result = run_sisyphus("scan", *args)
        return result

    def scan_json(self, *args: str):
        result = self.scan(*args, "--json")
        return result.returncode, json.loads(result.stdout)

    def test_finds_constant_patterns_dynamic_ones_and_bad_files(self) -> None:
        write(self.root, "pkg/a.py",
              "import re\n"
              "X = re.compile(r\"(a+)+$\")\n"
              "re.fullmatch(r\"\\s+$\", s)\n"
              "re.search(p, s)\n")
        write(self.root, "pkg/__pycache__/b.py", "import re\nre.compile('(a+)+$')\n")
        write(self.root, "pkg/bad.py", "def (:\n")
        write(self.root, "pkg/notes.txt", "re.compile('(a+)+$')\n")
        code, data = self.scan_json(os.path.join(self.root, "pkg"))
        self.assertEqual(code, 1)
        found = [(os.path.basename(r["path"]), r["line"], r["column"], r["call"], r["outcome"])
                 for r in data["results"]]
        self.assertEqual(found, [
            ("a.py", 2, 5, "re.compile", "EXPONENTIAL"),
            ("a.py", 3, 1, "re.fullmatch", "LINEAR"),
        ])
        self.assertEqual(data["results"][1]["mode"], "fullmatch")
        self.assertEqual([(os.path.basename(d["path"]), d["line"], d["column"])
                          for d in data["dynamic"]], [("a.py", 4, 1)])
        self.assertEqual([os.path.basename(s["path"]) for s in data["skipped"]], ["bad.py"])
        self.assertIn("syntax", data["skipped"][0]["reason"])

    def test_flags_adjacent_literals_and_keywords(self) -> None:
        write(self.root, "f.py",
              "import re\n"
              "re.search(\"a.b\", s, re.S | re.M)\n"
              "re.compile(\"(a+)\" \"+$\")\n"
              "re.sub(pattern='x', repl='', string=s, flags=re.IGNORECASE)\n"
              "re.match(f\"{v}\", s)\n"
              "re.compile('a', flags)\n")
        code, data = self.scan_json(self.root)
        rows = [(r["line"], r["pattern"], r["flags"], r["mode"]) for r in data["results"]]
        self.assertEqual(rows[:2], [(2, "a.b", "ms", "search"), (3, "(a+)+$", "", "search")])
        # IGNORECASE is outside the dialect: rejected by name, not guessed.
        self.assertEqual((rows[2][0], data["results"][2]["outcome"]), (4, "REJECTED"))
        self.assertEqual([d["line"] for d in data["dynamic"]], [5, 6])

    def test_columns_count_characters_not_bytes(self) -> None:
        write(self.root, "u.py", "import re\nx = '\u00e9\u00e9'; re.compile('a')\n")
        _, data = self.scan_json(self.root)
        # x, space, =, space, quote, two letters, quote, ;, space: the call starts at 11.
        self.assertEqual(data["results"][0]["column"], 11)

    def test_strict_turns_unproven_into_exit_three(self) -> None:
        write(self.root, "s.py", "import re\nre.compile('(a+)+')\n")
        self.assertEqual(self.scan(self.root).returncode, 0)
        self.assertEqual(self.scan(self.root, "--strict").returncode, 3)

    def test_fail_on_exponential_ignores_polynomial(self) -> None:
        write(self.root, "p.py", "import re\nre.search(r'\\s+$', s)\n")
        self.assertEqual(self.scan(self.root).returncode, 1)
        self.assertEqual(self.scan(self.root, "--fail-on", "exponential").returncode, 0)

    def test_exclude_glob_and_missing_path(self) -> None:
        write(self.root, "keep.py", "import re\nre.compile('(a+)+$')\n")
        write(self.root, "skip_me.py", "import re\nre.compile('(a+)+$')\n")
        _, data = self.scan_json(self.root, "--exclude", "skip_*")
        self.assertEqual([os.path.basename(r["path"]) for r in data["results"]], ["keep.py"])
        missing = self.scan(os.path.join(self.root, "nope"))
        self.assertEqual(missing.returncode, 2)
        self.assertIn("nope", missing.stderr)

    def test_text_output_is_one_line_per_finding_then_a_summary(self) -> None:
        write(self.root, "t.py", "import re\nre.compile('(a+)+$')\n")
        result = self.scan(self.root)
        first = result.stdout.splitlines()[0]
        self.assertTrue(first.endswith("t.py:2:1  EXPONENTIAL  (a+)+$  attack 'aa' * n + 'b'"),
                        first)
        self.assertRegex(result.stdout, r"\n  EXPONENTIAL +1\n")

    def test_declared_encoding_is_honoured(self) -> None:
        write(self.root, "l.py", "# -*- coding: latin-1 -*-\nimport re\nre.compile('\u00e9')\n",
              encoding="latin-1")
        _, data = self.scan_json(self.root)
        self.assertEqual(data["results"][0]["pattern"], "\u00e9")

    def test_json_is_identical_across_runs(self) -> None:
        write(self.root, "d.py", "import re\nre.compile('ab')\nre.match('cd', s)\n")
        first = self.scan(self.root, "--json").stdout
        self.assertEqual(first, self.scan(self.root, "--json").stdout)

    def test_import_aliases_are_followed(self) -> None:
        # docs/02 section 5.3, Tier 2: `import re as r` and `from re import compile`.
        write(self.root, "al.py",
              "import re as r\n"
              "from re import compile, search as find, DOTALL\n"
              "r.compile('(a+)+$')\n"
              "compile('ab')\n"
              "find('a.b', s, DOTALL | r.M)\n")
        _, data = self.scan_json(self.root)
        rows = [(x["line"], x["call"], x["pattern"], x["flags"], x["outcome"])
                for x in data["results"]]
        self.assertEqual(rows, [
            (3, "re.compile", "(a+)+$", "", "EXPONENTIAL"),
            (4, "re.compile", "ab", "", "LINEAR"),
            (5, "re.search", "a.b", "ms", data["results"][2]["outcome"]),
        ])

    def test_a_rebound_alias_is_not_guessed(self) -> None:
        # The name is bound again elsewhere, so a call through it may not be re at all.
        write(self.root, "rb.py",
              "from re import compile\n"
              "def compile(x):\n"
              "    return x\n"
              "compile('(a+)+$')\n")
        _, data = self.scan_json(self.root)
        self.assertEqual(data["results"], [])


class ScanLimitTests(unittest.TestCase):
    """Boundaries of MAX_SCAN_FILE_BYTES and MAX_SCAN_FILES (docs/02 section 9), with
    the limits patched small so the files stay tiny."""

    def setUp(self) -> None:
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)

    def test_file_at_the_byte_limit_is_read_and_one_byte_more_is_skipped(self) -> None:
        from unittest import mock

        from sisyphus import limits
        from sisyphus.scan import scan

        line = "import re\nre.compile('ab')\n"  # 27 bytes
        write(self.root, "at.py", line)
        write(self.root, "over.py", line + "#")
        with mock.patch.object(limits, "MAX_SCAN_FILE_BYTES", len(line)):
            result = scan([self.root])
        self.assertEqual([os.path.basename(f.site.path) for f in result.findings], ["at.py"])
        self.assertEqual([os.path.basename(s.path) for s in result.skipped], ["over.py"])
        self.assertIn("larger than %d bytes" % len(line), result.skipped[0].reason)

    def test_walk_stops_one_file_past_the_file_limit(self) -> None:
        from unittest import mock

        from sisyphus import limits
        from sisyphus.scan import python_files

        for name in ("a.py", "b.py"):
            write(self.root, name, "")
        with mock.patch.object(limits, "MAX_SCAN_FILES", 2):
            files, _, reached = python_files([self.root], ())
            self.assertEqual((len(files), reached), (2, False))
            write(self.root, "c.py", "")
            files, _, reached = python_files([self.root], ())
            self.assertEqual(([os.path.basename(f) for f in files], reached), (["a.py", "b.py"], True))


if __name__ == "__main__":
    unittest.main()
