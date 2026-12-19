"""A work budget: units of work spent against one limit from ``sisyphus.limits``.

Invariant: once more units are spent than the limit allows, ``spend`` raises
``AnalysisBudgetExceeded``, naming the limit, the total reached and the maximum, and
nothing is spent without being counted toward that total. The limit is read when the
budget is made, so a test can lower it around one call.
"""

from __future__ import annotations

from sisyphus import limits
from sisyphus.errors import AnalysisBudgetExceeded


class Budget:
    def __init__(self, constant: str) -> None:
        self.name = limits.LIMIT_NAMES[constant]
        self.maximum: int = getattr(limits, constant)
        self.used = 0

    def spend(self, units: int = 1) -> None:
        self.used += units
        if self.used > self.maximum:
            raise AnalysisBudgetExceeded(self.name, self.used, self.maximum)
