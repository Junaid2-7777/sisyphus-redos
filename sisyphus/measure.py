"""Each run must fit both its own step limit and the unspent total for one pattern."""

from __future__ import annotations

from sisyphus import limits


class StepBudget:
    """Account for one run at a time. Only a positive charge can succeed."""

    def __init__(self) -> None:
        self._per_run = limits.MAX_STEPS_PER_RUN
        self._remaining = limits.MAX_TOTAL_STEPS

    @property
    def allowance(self) -> int:
        """Return the most steps available to the next run."""
        return min(self._per_run, self._remaining)

    def try_spend(self, steps: int) -> bool:
        """Charge one run in full or refuse it without changing the balance."""
        if not 0 < steps <= self.allowance:
            return False
        self._remaining -= steps
        return True
