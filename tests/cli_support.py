"""Child-process tests use raw input bytes, an ASCII output check and a watchdog."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from typing import Optional


ROOT = Path(__file__).resolve().parents[1]
COMMAND = [sys.executable, "-m", "sisyphus"]


def run_raw(
    *args: str, data: bytes = b"", hash_seed: Optional[int] = None,
) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    if hash_seed is not None:
        env["PYTHONHASHSEED"] = str(hash_seed)
        env["PYTHONIOENCODING"] = "ascii:strict"
        env["NO_COLOR"] = "1"
    return subprocess.run(
        COMMAND + list(args), cwd=ROOT, input=data, capture_output=True, timeout=60,
        env=env,
    )


def run_sisyphus(*args: str, data: bytes = b"") -> subprocess.CompletedProcess:
    result = run_raw(*args, data=data)
    return subprocess.CompletedProcess(
        result.args, result.returncode,
        result.stdout.decode("ascii").replace("\r\n", "\n"),
        result.stderr.decode("ascii").replace("\r\n", "\n"),
    )
