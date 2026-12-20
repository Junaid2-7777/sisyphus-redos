"""Keep README claims, dialect exclusions and limits tied to collected tests."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from sisyphus import limits

ROOT = Path(__file__).resolve().parents[1]


def collected_ids() -> set[str]:
    """Collect with the same import root as python -m unittest."""
    loader = unittest.TestLoader()
    pending = [loader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))]
    if loader.errors:
        raise AssertionError("\n".join(loader.errors))
    names = set()
    while pending:
        item = pending.pop()
        if isinstance(item, unittest.TestSuite):
            pending.extend(item)
        else:
            names.add(item.id())
    return names


def read_rows(markdown: str) -> dict[str, tuple[str, list[str]]]:
    """Require the whole test cell to contain comma-separated names."""
    rows = {}
    for line in markdown.splitlines():
        if not line.startswith("|") or line.startswith(("| ID |", "|---")):
            continue
        cells = line.split("|")
        if len(cells) != 5 or cells[-1].strip():
            raise ValueError(f"malformed ledger row: {line}")
        key, claim, tests = (cell.strip() for cell in cells[1:4])
        if not re.fullmatch(r"[CDL]-[0-9]{2,}", key) or not claim:
            raise ValueError(f"bad claim: {line}")
        if key in rows:
            raise ValueError(f"duplicate claim: {key}")
        names = [part.strip() for part in tests.split(",")]
        if any(not re.fullmatch(r"`tests(?:\.\w+){3,}`", name) for name in names):
            raise ValueError(f"bad test list: {key}")
        rows[key] = claim, [name[1:-1] for name in names]
    return rows


class ClaimsLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = read_rows((ROOT / "docs/CLAIMS.md").read_text(encoding="utf-8"))

    def test_bad_rows_fail_even_when_one_test_name_is_valid(self):
        row = "| C-99 | Claim | `tests.test_file.Case.test_name` |"
        for bad in (row + "\n" + row, row[:-2] + ", typo |", "| C-99 | Claim | |",
                    row.replace("Claim", ""), row[:-1]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                read_rows(bad)

    def test_readme_and_public_rows_match_in_both_directions(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        markers = set(re.findall(r"\[(C-[^\]\n]*)\]", readme))
        self.assertTrue(markers)
        public = set()
        for key, (claim, _) in self.rows.items():
            self.assertEqual(claim.startswith("internal "), not key.startswith("C-"), key)
            if key.startswith("C-"):
                public.add(key)
        self.assertEqual(markers, public)

    def test_every_named_test_is_collected(self):
        collected = collected_ids()
        for key, (_, names) in self.rows.items():
            with self.subTest(key=key):
                self.assertEqual(set(names) - collected, set())

    def inventory(self, prefix):
        labels = []
        for key, (claim, _) in self.rows.items():
            if key.startswith(prefix):
                match = re.match(r"internal `([^`]+)`", claim)
                self.assertIsNotNone(match, key)
                labels.append(match.group(1))
        return labels

    def test_every_limit_has_its_own_row(self):
        expected = [name for name in vars(limits) if name.startswith("MAX_")]
        self.assertCountEqual(self.inventory("L-"), expected)

    def test_every_unsupported_feature_has_its_own_row(self):
        dialect = (ROOT / "docs/03-regex-dialect.md").read_text(encoding="utf-8")
        section = dialect.split("## 4. Rejected as unsupported\n", 1)[1].split("\n## ", 1)[0]
        # A conditional includes an escaped pipe in the first column.
        table = [line for line in section.splitlines() if line.startswith("|")]
        self.assertTrue(table[0].startswith("| Syntax | Feature name"))
        features = [line.rsplit("|", 3)[1].strip().strip("`") for line in table[2:]]
        self.assertTrue(features)
        self.assertCountEqual(self.inventory("D-"), features)
