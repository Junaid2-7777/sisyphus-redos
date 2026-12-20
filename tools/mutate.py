"""Measure a fixed sample of presentation and input mutations in a disposable copy.

A successful baseline is mandatory. Each experiment changes one expression,
runs the suite with the nearest test module first and stops on a failure.
Crashes, missing tests and a stale edit are not evidence of a detection.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import Iterator, Optional

ROOT = Path(__file__).resolve().parents[1]
# Source module, first test module, old text, replacement.
SAMPLE = (
    ("tui", "tui", "columns >= 150", "columns > 150"),
    ("tui", "tui", "145 - 120", "145 - 119"),
    ("explain", "explain", "len(intervals) > 4", "len(intervals) >= 4"),
    ("explain", "explain", 'if greedy else', 'if not greedy else'),
    ("pattern_input", "pattern_input", "pattern[:-2]", "pattern[:-1]"),
    ("pattern_input", "pattern_input", 'pattern.endswith(("\\r", "\\n"))', 'pattern.endswith("\\n")'),
    ("report", "json_schema", '"schema_version": 1', '"schema_version": 2'),
    ("report", "report", 'or "\'\'"', 'or "(empty)"'),
)


def replace_one(source: str, before: str, after: str) -> str:
    if before == after or not before or source.count(before) != 1:
        raise ValueError(f"expected one unambiguous edit of {before!r}")
    return source.replace(before, after, 1)


@contextmanager
def changed(path: Path, before: str, after: str) -> Iterator[None]:
    original = path.read_bytes()
    edited = replace_one(original.decode("utf-8"), before, after)
    try:
        path.write_bytes(edited.encode("utf-8"))
        yield
    finally:
        path.write_bytes(original)


def _passing_count(log: str) -> int:
    match = re.search(r"^Ran ([1-9][0-9]*) tests? in .+$", log, re.MULTILINE)
    if not match or log.strip().splitlines()[-1] != "OK":
        raise RuntimeError("expected a complete green test run")
    return int(match.group(1))


def classify(status: int, log: str, baseline: int) -> Optional[str]:
    """Return the detecting test ID or None for a complete passing suite."""
    if status == 0 and _passing_count(log) == baseline:
        return None
    failure = re.search(r"^FAIL: (\w+) \((tests\.[\w.]+)\)", log, re.MULTILINE)
    if status == 1 and failure and "FAILED (failures=1)" in log:
        name, case = failure.groups()
        return case if case.endswith("." + name) else f"{case}.{name}"
    raise RuntimeError("inconclusive test run\n" + log[-800:])


def summarize(rows: list[dict]) -> dict:
    detected = sum(row["detected_by"] is not None for row in rows)
    return {
        "sample_size": len(rows),
        "detected": detected,
        "survived": len(rows) - detected,
        "kill_rate_percent": round(100 * detected / len(rows), 2),
        "mutations": rows,
    }


def _copy(root: Path) -> None:
    for folder in ("sisyphus", "tests", "tools", "corpus"):
        shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
    (root / "docs").mkdir()
    for name in ("README.md", "ascii-art.txt", "pyproject.toml",
                 "docs/CLAIMS.md", "docs/03-regex-dialect.md"):
        shutil.copyfile(ROOT / name, root / name)


def _run(root: Path, first: str = "") -> tuple[int, str]:
    command = [sys.executable, "-m", "unittest", "-f"]
    if first:
        modules = sorted(".".join(p.relative_to(root).with_suffix("").parts)
                         for p in (root / "tests").rglob("test*.py"))
        modules.remove("tests.test_" + first)
        command.extend(["tests.test_" + first, *modules])
    # Fresh imports matter for substitutions of equal byte length.
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHON_COLORS="0", NO_COLOR="1")
    env.pop("PYTHONPATH", None)
    run = subprocess.run(command, cwd=root, env=env, capture_output=True)
    return run.returncode, run.stderr.decode("utf-8", "replace").replace("\r\n", "\n")


def experiment(root: Path) -> dict:
    _copy(root)
    print("Checking the unmodified copy...", file=sys.stderr, flush=True)
    status, log = _run(root)
    if status:
        raise RuntimeError("baseline failed\n" + log[-800:])
    baseline = _passing_count(log)
    rows = []
    for module, first, before, after in SAMPLE:
        target = root / "sisyphus" / (module + ".py")
        print(f"{module}: {before} -> {after}", file=sys.stderr, flush=True)
        with changed(target, before, after):
            detector = classify(*_run(root, first), baseline)
        rows.append({"module": module, "before": before, "after": after, "detected_by": detector})
    return {"baseline": baseline, **summarize(rows)}


def main() -> int:
    try:
        with TemporaryDirectory(prefix="sisyphus-sample-") as directory:
            result = experiment(Path(directory))
    except (ValueError, OSError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
