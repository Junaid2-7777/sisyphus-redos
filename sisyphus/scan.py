"""Find regular expressions in Python source and check each one (docs/02 section 5.3).

Invariant: source is only parsed, never executed or imported. A pattern or flag
expression that is not a constant is listed as dynamic and never guessed at. Every
file is accounted for: it yields results, or it is listed as skipped with a reason.
The walk and the output are sorted, so the same tree always gives the same report.
"""

from __future__ import annotations

import ast
import fnmatch
import io
import os
import tokenize
from typing import Dict, FrozenSet, List, NamedTuple, Optional, Sequence, Set, Tuple

from sisyphus import limits
from sisyphus.verdict import Verdict, decide

SKIPPED_DIRECTORIES = frozenset(
    (".git", "node_modules", "__pycache__", "venv", ".venv", "build", "dist")
)

# Position of the flags argument in each call, after the pattern at 0.
FLAGS_POSITION = {
    "compile": 1, "search": 2, "match": 2, "fullmatch": 2, "findall": 2, "finditer": 2,
    "split": 3, "sub": 4, "subn": 4,
}
MODE = {"match": "match", "fullmatch": "fullmatch"}
FLAG_LETTERS = {
    "A": "a", "ASCII": "a", "I": "i", "IGNORECASE": "i", "M": "m", "MULTILINE": "m",
    "S": "s", "DOTALL": "s", "U": "u", "UNICODE": "u", "X": "x", "VERBOSE": "x",
}


class Site(NamedTuple):
    path: str
    line: int
    column: int
    call: str


class Finding(NamedTuple):
    site: Site
    verdict: Verdict


class Skipped(NamedTuple):
    path: str
    reason: str


class ScanResult(NamedTuple):
    findings: Tuple[Finding, ...]
    dynamic: Tuple[Site, ...]
    skipped: Tuple[Skipped, ...]
    unreadable_roots: Tuple[str, ...]
    file_limit_reached: bool
    files: int


def _display_path(path: str) -> str:
    return path.replace(os.sep, "/")


def _excluded(path: str, excludes: Sequence[str]) -> bool:
    name = os.path.basename(path)
    shown = _display_path(path)
    return any(fnmatch.fnmatch(name, glob) or fnmatch.fnmatch(shown, glob) for glob in excludes)


def python_files(roots: Sequence[str], excludes: Sequence[str]
                 ) -> Tuple[List[str], List[str], bool]:
    """Sorted ``*.py`` files under the roots, the roots that do not exist, and whether
    ``MAX_SCAN_FILES`` stopped the walk. Directory links are not followed."""
    files: List[str] = []
    missing: List[str] = []
    for root in roots:
        if os.path.isfile(root):
            if not _excluded(root, excludes):
                files.append(root)
            continue
        if not os.path.isdir(root):
            missing.append(root)
            continue
        for directory, subdirectories, names in os.walk(root):
            subdirectories[:] = sorted(
                name for name in subdirectories
                if name not in SKIPPED_DIRECTORIES
                and not _excluded(os.path.join(directory, name), excludes)
            )
            for name in sorted(names):
                path = os.path.join(directory, name)
                if name.endswith(".py") and not _excluded(path, excludes):
                    if len(files) >= limits.MAX_SCAN_FILES:
                        return files, missing, True
                    files.append(path)
    return files, missing, False


class _Names(NamedTuple):
    """How ``re`` is reachable in one file: module names (``re`` or an ``import re as``
    alias), and functions and flags imported by name with ``from re import``."""

    modules: FrozenSet[str]
    functions: Dict[str, str]
    flags: Dict[str, str]


def _names(tree: ast.AST) -> _Names:
    """Aliases bound only by the import itself. A name bound any other way in the file
    (assignment, def, class, argument, another import) may not be ``re``, so it is
    dropped rather than guessed at."""
    modules = {"re"}
    functions: Dict[str, str] = {}
    flags: Dict[str, str] = {}
    other: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                (modules.add if alias.name == "re" else other.add)(bound)
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                bound = alias.asname or alias.name
                if node.module == "re" and alias.name in FLAGS_POSITION:
                    functions[bound] = alias.name
                elif node.module == "re" and alias.name in FLAG_LETTERS:
                    flags[bound] = FLAG_LETTERS[alias.name]
                else:
                    other.add(bound)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            other.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            other.add(node.name)
        elif isinstance(node, ast.arg):
            other.add(node.arg)
    return _Names(
        frozenset(modules - other),
        {name: target for name, target in functions.items() if name not in other},
        {name: letter for name, letter in flags.items() if name not in other},
    )


def _flags(node: Optional[ast.expr], names: _Names) -> Optional[str]:
    """Flag letters of a constant expression over ``re`` names, or None."""
    if node is None:
        return ""
    letters = set()
    pending = [node]
    while pending:
        part = pending.pop()
        if isinstance(part, ast.BinOp) and isinstance(part.op, ast.BitOr):
            pending.extend((part.left, part.right))
        elif (isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name)
              and part.value.id in names.modules and part.attr in FLAG_LETTERS):
            letters.add(FLAG_LETTERS[part.attr])
        elif isinstance(part, ast.Name) and part.id in names.flags:
            letters.add(names.flags[part.id])
        elif isinstance(part, ast.Constant) and part.value == 0 and type(part.value) is int:
            continue
        else:
            return None
    return "".join(sorted(letters))


def _argument(call: ast.Call, position: int, keyword: str) -> Optional[ast.expr]:
    if len(call.args) > position:
        return call.args[position]
    for item in call.keywords:
        if item.arg == keyword:
            return item.value
    return None


def _column(lines: List[bytes], line: int, byte_offset: int) -> int:
    """ast gives UTF-8 byte offsets; report characters, counted from 1."""
    return len(lines[line - 1][:byte_offset].decode("utf-8", "replace")) + 1


def _read(path: str) -> Tuple[Optional[str], Optional[str]]:
    try:
        size = os.path.getsize(path)
        if size > limits.MAX_SCAN_FILE_BYTES:
            return None, "file larger than %d bytes" % limits.MAX_SCAN_FILE_BYTES
        with open(path, "rb") as stream:
            data = stream.read()
    except OSError as error:
        return None, "cannot read: %s" % (error.strerror or error.__class__.__name__)
    try:
        encoding, _ = tokenize.detect_encoding(io.BytesIO(data).readline)
        return data.decode(encoding), None
    except (SyntaxError, LookupError, UnicodeDecodeError) as error:
        return None, "cannot decode: %s" % error


def _sites(path: str, source: str) -> Tuple[List[Tuple[Site, str, str, str]], List[Site]]:
    """Constant patterns as (site, pattern, flags, mode), and dynamic sites."""
    tree = ast.parse(source, filename=path)
    lines = source.encode("utf-8").splitlines() or [b""]
    constant: List[Tuple[Site, str, str, str]] = []
    dynamic: List[Site] = []
    names = _names(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if (isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name)
                and function.value.id in names.modules and function.attr in FLAGS_POSITION):
            name = function.attr
        elif isinstance(function, ast.Name) and function.id in names.functions:
            name = names.functions[function.id]
        else:
            continue
        site = Site(_display_path(path), node.lineno,
                    _column(lines, node.lineno, node.col_offset), "re." + name)
        pattern = _argument(node, 0, "pattern")
        flags = _flags(_argument(node, FLAGS_POSITION[name], "flags"), names)
        if (isinstance(pattern, ast.Constant) and isinstance(pattern.value, str)
                and flags is not None):
            constant.append((site, pattern.value, flags, MODE.get(name, "search")))
        else:
            dynamic.append(site)
    return constant, dynamic


def _order(site: Site) -> Tuple[str, int, int]:
    return site.path, site.line, site.column


def scan(roots: Sequence[str], excludes: Sequence[str] = ()) -> ScanResult:
    files, missing, limit_reached = python_files(roots, excludes)
    findings: List[Finding] = []
    dynamic: List[Site] = []
    skipped: List[Skipped] = []
    verdicts: Dict[Tuple[str, str, str], Verdict] = {}
    for path in files:
        source, problem = _read(path)
        if source is None:
            skipped.append(Skipped(_display_path(path), problem))
            continue
        try:
            constant, found_dynamic = _sites(path, source)
        except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
            reason = "syntax error" if isinstance(error, SyntaxError) else "cannot parse"
            skipped.append(Skipped(_display_path(path), "%s: %s" % (reason, error)))
            continue
        dynamic.extend(found_dynamic)
        for site, pattern, flags, mode in constant:
            key = (pattern, flags, mode)
            if key not in verdicts:
                verdicts[key] = decide(pattern, flags, mode)
            findings.append(Finding(site, verdicts[key]))
    findings.sort(key=lambda finding: _order(finding.site))
    dynamic.sort(key=_order)
    return ScanResult(tuple(findings), tuple(dynamic), tuple(skipped), tuple(missing),
                      limit_reached, len(files))
