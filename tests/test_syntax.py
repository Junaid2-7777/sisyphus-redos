"""Syntax tree nodes: equality, hashing and repr must work on every tree the parser can
return, including the deepest one the nesting limit allows, on the 3.9 floor.

Found by the adversarial parser review: generated dataclass methods recurse, and a
depth-200 tree of the form (?:(?:a)*)* needs several interpreter frames per level.
"""

from __future__ import annotations

import copy
import unittest

from sisyphus import limits, syntax
from sisyphus.charset import CharSet
from sisyphus.parser import parse


def deepest_pattern(depth: int) -> str:
    # Each level adds a Group, a Repeat and a Cat, which maximises nodes per level.
    return "(?:x|y" * depth + "a" + ")*b" * depth


class DeepTreeTests(unittest.TestCase):
    def setUp(self):
        self.pattern = deepest_pattern(limits.MAX_NESTING_DEPTH)
        self.tree = parse(self.pattern).tree

    def test_equal_deep_trees_compare_equal(self):
        self.assertEqual(self.tree, parse(self.pattern).tree)

    def test_deep_trees_differing_at_the_bottom_compare_unequal(self):
        other = parse(self.pattern.replace("a", "c", 1)).tree
        self.assertNotEqual(self.tree, other)

    def test_equal_deep_trees_hash_equal(self):
        self.assertEqual(hash(self.tree), hash(parse(self.pattern).tree))

    def test_deep_tree_repr_does_not_recurse(self):
        text = repr(self.tree)
        self.assertEqual(text.count("Group("), limits.MAX_NESTING_DEPTH)

    def test_deep_tree_deepcopy_is_equal(self):
        self.assertEqual(copy.deepcopy(self.tree), self.tree)


class NodeSemanticsTests(unittest.TestCase):
    def test_positions_do_not_affect_equality_or_hash(self):
        first = syntax.Char(CharSet.of("a"), start=0, end=1)
        second = syntax.Char(CharSet.of("a"), start=5, end=6)
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))

    def test_different_node_types_with_same_fields_are_unequal(self):
        self.assertNotEqual(syntax.Empty(), syntax.Assert(syntax.BOS))

    def test_repeat_bounds_and_greediness_affect_equality(self):
        body = syntax.Char(CharSet.of("a"))
        self.assertNotEqual(syntax.Repeat(body, 0, None, True), syntax.Repeat(body, 0, None, False))
        self.assertNotEqual(syntax.Repeat(body, 0, None, True), syntax.Repeat(body, 1, None, True))

    def test_nodes_are_immutable(self):
        node = syntax.Empty()
        with self.assertRaises(AttributeError):
            node.start = 3  # type: ignore[misc]

    def test_repr_names_fields(self):
        node = syntax.Repeat(syntax.Char(CharSet.of("a")), 1, None, True)
        self.assertEqual(
            repr(node),
            "Repeat(body=Char(charset=CharSet('[a]')), min=1, max=None, greedy=True)",
        )


if __name__ == "__main__":
    unittest.main()
