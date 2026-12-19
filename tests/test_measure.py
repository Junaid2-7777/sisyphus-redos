"""One run must fit both the individual limit and the remaining total.

The limits come from docs/02-product-spec.md section 9. Small counts below are
hand traces from StepCountTests in test_matcher_semantics.py. A single CHAR
followed by MATCH costs two steps, and a failed CHAR before that costs one more.
"""

from __future__ import annotations

import unittest
from itertools import permutations
from unittest import mock

from sisyphus import limits
from sisyphus.measure import StepBudget


def small_budget(total: int = 5) -> StepBudget:
    with mock.patch.multiple(limits, MAX_STEPS_PER_RUN=3, MAX_TOTAL_STEPS=total):
        return StepBudget()


class StepBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.budget = small_budget()

    def test_run_one_below_limit_leaves_a_full_run(self) -> None:
        self.assertTrue(self.budget.try_spend(2))
        self.assertEqual(self.budget.allowance, 3)

    def test_run_at_limit_leaves_only_the_remainder(self) -> None:
        self.assertTrue(self.budget.try_spend(3))
        self.assertEqual(self.budget.allowance, 2)

    def test_run_one_over_limit_is_refused_without_taking_steps(self) -> None:
        self.assertFalse(self.budget.try_spend(4))
        self.assertTrue(self.budget.try_spend(3))
        self.assertTrue(self.budget.try_spend(2))

    def test_one_step_left_can_be_spent_only_once(self) -> None:
        self.assertTrue(self.budget.try_spend(2))
        self.assertTrue(self.budget.try_spend(2))
        self.assertEqual(self.budget.allowance, 1)
        self.assertTrue(self.budget.try_spend(1))
        self.assertEqual(self.budget.allowance, 0)
        self.assertFalse(self.budget.try_spend(1))

    def test_one_over_total_is_refused_even_within_run_limit(self) -> None:
        self.assertTrue(self.budget.try_spend(3))
        self.assertFalse(self.budget.try_spend(3))
        self.assertEqual(self.budget.allowance, 2)

    def test_nonpositive_request_cannot_make_progress_or_restore_steps(self) -> None:
        self.assertTrue(self.budget.try_spend(3))
        self.assertFalse(self.budget.try_spend(-1))
        self.assertFalse(self.budget.try_spend(0))
        self.assertEqual(self.budget.allowance, 2)

    def test_total_can_be_smaller_than_the_first_run_limit(self) -> None:
        other = small_budget(total=1)
        self.assertEqual(other.allowance, 1)
        self.assertTrue(other.try_spend(1))
        self.assertEqual(other.allowance, 0)
        self.assertEqual(self.budget.allowance, 3)

    def test_refusals_do_not_affect_valid_charges_in_any_order(self) -> None:
        # Only 2 and 3 fit individually, and together they use exactly 5 steps.
        for order in permutations((-1, 0, 2, 3, 4)):
            with self.subTest(order=order):
                budget = small_budget()
                for steps in order:
                    self.assertEqual(budget.try_spend(steps), steps in (2, 3))
                self.assertEqual(budget.allowance, 0)

    def test_published_total_covers_ten_full_runs(self) -> None:
        # Product spec section 9 allows 5,000,000 steps in lots of up to 500,000.
        budget = StepBudget()
        for _ in range(10):
            self.assertEqual(budget.allowance, 500_000)
            self.assertTrue(budget.try_spend(500_000))
        self.assertEqual(budget.allowance, 0)
        self.assertFalse(budget.try_spend(1))


if __name__ == "__main__":
    unittest.main()
