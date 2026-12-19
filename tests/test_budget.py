"""Work budgets and counted character set operations.

A ``Budget`` spends units against one limit from ``sisyphus.limits`` and raises
``AnalysisBudgetExceeded`` once the total passes it (docs/02-product-spec.md section 9).
``SetOperations`` charges intersections and unions by the intervals they walk, and
remembers intersections up to ``MAX_CACHED_INTERVALS``. Expected charges are counted by
hand from the intervals of each operand, written out in the comments.
"""

from __future__ import annotations

import unittest
from unittest import mock

from sisyphus import limits
from sisyphus.budget import Budget
from sisyphus.charset import CharSet, SetOperations
from sisyphus.errors import AnalysisBudgetExceeded, SisyphusError

# Three intervals: [a], [c], [e].
ACE = CharSet.of("ace")
# Two intervals: [a-b], [e].
ABE = CharSet.of("abe")
A = CharSet.of("a")
B = CharSet.of("b")
C = CharSet.of("c")


class BudgetTests(unittest.TestCase):
    def test_spending_up_to_the_maximum_is_allowed(self):
        with mock.patch.object(limits, "MAX_CHARSET_WORK", 5):
            budget = Budget("MAX_CHARSET_WORK")
            budget.spend(2)
            budget.spend(3)
        self.assertEqual(budget.used, 5)

    def test_passing_the_maximum_raises_with_the_total_reached(self):
        with mock.patch.object(limits, "MAX_CHARSET_WORK", 5):
            budget = Budget("MAX_CHARSET_WORK")
            budget.spend(4)
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                budget.spend(3)
        self.assertIsInstance(caught.exception, SisyphusError)
        self.assertEqual(caught.exception.limit, "character set work")
        self.assertEqual(caught.exception.value, 7)
        self.assertEqual(caught.exception.maximum, 5)

    def test_one_unit_at_a_time_raises_one_past_the_maximum(self):
        with mock.patch.object(limits, "MAX_PRODUCT_STEPS", 2):
            budget = Budget("MAX_PRODUCT_STEPS")
            budget.spend()
            budget.spend()
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                budget.spend()
        self.assertEqual(caught.exception.value, 3)


class SetOperationsTests(unittest.TestCase):
    def operations(self, work: int = 1000) -> SetOperations:
        with mock.patch.object(limits, "MAX_CHARSET_WORK", work):
            return SetOperations(Budget("MAX_CHARSET_WORK"))

    def test_results_are_the_set_operations(self):
        operations = self.operations()
        self.assertEqual(operations.intersect(ACE, ABE), CharSet.of("ae"))
        self.assertEqual(operations.union(ACE, ABE), CharSet.of("abce"))

    def test_an_intersection_costs_the_intervals_of_both_operands(self):
        operations = self.operations()
        operations.intersect(ACE, ABE)
        self.assertEqual(operations.work.used, 3 + 2)

    def test_a_remembered_intersection_costs_nothing(self):
        operations = self.operations()
        operations.intersect(ACE, ABE)
        operations.intersect(ACE, ABE)
        self.assertEqual(operations.work.used, 5)

    def test_a_union_costs_the_intervals_of_both_operands_every_time(self):
        operations = self.operations()
        operations.union(ACE, ABE)
        operations.union(ACE, ABE)
        self.assertEqual(operations.work.used, 10)

    def test_work_past_the_budget_raises(self):
        operations = self.operations(work=9)
        operations.intersect(ACE, ABE)
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            operations.intersect(ABE, ACE)
        self.assertEqual(caught.exception.limit, "character set work")
        self.assertEqual(caught.exception.value, 10)

    def test_nothing_more_is_remembered_past_the_cache_limit(self):
        # ACE & ABE = [a], [e]: two intervals, which fit a cache of 2. ABE & ACE is the
        # same set, but a new key; it would make 4, so it is not kept, and each call
        # costs 5 again.
        with mock.patch.object(limits, "MAX_CACHED_INTERVALS", 2):
            operations = self.operations()
            operations.intersect(ACE, ABE)
            operations.intersect(ABE, ACE)
            operations.intersect(ABE, ACE)
            operations.intersect(ACE, ABE)
        self.assertEqual(operations.work.used, 5 + 5 + 5)

    def test_an_empty_result_still_counts_one_toward_the_cache(self):
        # [a] & [b] is empty. Each entry counts at least one, so a cache of 1 holds
        # it and nothing else: [a] & [c] costs 2 each time.
        with mock.patch.object(limits, "MAX_CACHED_INTERVALS", 1):
            operations = self.operations()
            operations.intersect(A, B)
            operations.intersect(A, B)
            operations.intersect(A, C)
            operations.intersect(A, C)
        self.assertEqual(operations.work.used, 2 + 0 + 2 + 2)

    def test_an_equal_set_that_is_another_object_costs_its_intervals_once(self):
        # Regression from the third M3 review: finding a remembered result for a set
        # equal to a known one, but a different object, compares the two interval by
        # interval, and that cost nothing. With large classes it took 30 seconds.
        # Now the first meeting costs the set's intervals (3 for [a], [c], [e]), and
        # after that the object is known and costs nothing.
        operations = self.operations()
        operations.intersect(ACE, ABE)
        other_ace = CharSet.of("ace")
        operations.intersect(other_ace, ABE)
        operations.intersect(other_ace, ABE)
        operations.intersect(CharSet.of("ace"), ABE)
        self.assertEqual(operations.work.used, 5 + 3 + 0 + 3)

    def test_results_equal_to_a_known_set_are_that_set(self):
        # So that passing a result back in finds it without comparing: [a-e] & [c]
        # is [c], equal to C, and comes back as C itself, at no extra cost.
        operations = self.operations()
        operations.intersect(C, A)
        result = operations.intersect(CharSet.range(ord("a"), ord("e")), C)
        self.assertIs(result, C)
        operations.intersect(result, A)
        self.assertEqual(operations.work.used, 2 + 2)

    def test_canonical_gives_one_object_per_content(self):
        operations = self.operations()
        first = operations.canonical(CharSet.of("xy"))
        second = operations.canonical(CharSet.of("xy"))
        self.assertIs(first, second)
        # [x-y] is one interval: the second meeting costs 1.
        self.assertEqual(operations.work.used, 1)


if __name__ == "__main__":
    unittest.main()
