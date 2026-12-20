"""Run a verdict's attack on this machine's ``re`` module (docs/04-theory.md section 10).

Invariant: confirmation is a report, never an input to the verdict. It is the only
module with wall-clock limits (AGENTS.md, robustness rule 3). Each run is a child
process started with an argument list, so a runaway match is killed by the timeout and
never blocks the caller; nothing goes through a shell.
"""

from __future__ import annotations

import platform
import subprocess
import sys
from typing import List, NamedTuple, Optional, Sequence

from sisyphus import limits
from sisyphus.verdict import EXPONENTIAL, POLYNOMIAL, Verdict

TIMEOUT_SECONDS = 5.0
SLOW_SECONDS = 0.05
EXTRA_POINTS = 4
EXPONENTIAL_FACTOR = 1.5
POLYNOMIAL_FACTOR = 3.0
TIMEOUT_AFTER_SECONDS = 0.5
INTERVALS = 3

# The child times only the match, not its own start-up.
_CHILD = (
    "import re, sys, time\n"
    "pattern, letters, mode, prefix, pump, suffix, n = sys.argv[1:]\n"
    "flags = 0\n"
    "for letter in letters:\n"
    "    flags |= getattr(re, letter.upper())\n"
    "compiled = re.compile(pattern, flags)\n"
    "text = prefix + pump * int(n) + suffix\n"
    "start = time.perf_counter()\n"
    "getattr(compiled, mode)(text)\n"
    "print(repr(time.perf_counter() - start))\n"
)


class Run(NamedTuple):
    n: int
    seconds: Optional[float]
    timed_out: bool


class Confirmation(NamedTuple):
    engine: str
    runs: Sequence[Run]
    reproduced: bool


def reproduced(outcome: str, points: Sequence[Run]) -> bool:
    """The rule of theory section 10 over the runs taken once a run passed 50 ms."""
    for before, after in zip(points, points[1:]):
        if after.timed_out and before.seconds is not None and before.seconds > TIMEOUT_AFTER_SECONDS:
            return True
    factor = EXPONENTIAL_FACTOR if outcome == EXPONENTIAL else POLYNOMIAL_FACTOR
    timed = [point.seconds for point in points if point.seconds is not None]
    if len(timed) < INTERVALS + 1:
        return False
    return all(after >= factor * before for before, after in zip(timed, timed[1:]))


def _run(verdict: Verdict, n: int, timeout: float) -> Run:
    candidate = verdict.candidate
    arguments = [
        sys.executable, "-I", "-c", _CHILD, verdict.pattern, verdict.flags, verdict.mode,
        candidate.prefix, candidate.pump, candidate.suffix, str(n),
    ]
    try:
        finished = subprocess.run(arguments, capture_output=True, text=True, timeout=timeout,
                                  check=True)
    except subprocess.TimeoutExpired:
        return Run(n, None, True)
    return Run(n, float(finished.stdout), False)


def confirm(verdict: Verdict, timeout: float = TIMEOUT_SECONDS) -> Optional[Confirmation]:
    """Time the attack at growing ``n``; None if the verdict has nothing to run."""
    if verdict.outcome not in (EXPONENTIAL, POLYNOMIAL) or verdict.candidate is None:
        return None
    candidate = verdict.candidate
    engine = "%s %s" % (platform.python_implementation(), platform.python_version())
    fixed = len(candidate.prefix) + len(candidate.suffix)
    taken: List[Run] = []
    slow: List[Run] = []
    n = 1
    while fixed + n * len(candidate.pump) <= limits.MAX_ATTACK_LENGTH:
        run = _run(verdict, n, timeout)
        taken.append(run)
        if slow or run.timed_out or run.seconds > SLOW_SECONDS:
            slow.append(run)
            if run.timed_out or len(slow) > EXTRA_POINTS:
                break
        n = n + 1 if verdict.outcome == EXPONENTIAL else n * 2
    return Confirmation(engine, tuple(taken), reproduced(verdict.outcome, slow))
