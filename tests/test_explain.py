"""Syntax explanations use character offsets and the exact section 4.3 program.

Expected listings are hand compilations using docs/05-architecture.md. In
particular, a group saves its two ends, a repeat uses one loop and MATCH is
a separate instruction even in an empty program.
"""

from __future__ import annotations

import unittest

from sisyphus.explain import explain
from tests.cli_support import run_raw, run_sisyphus


class ExplainTests(unittest.TestCase):
    def explain(self, pattern):
        result = run_sisyphus("explain", "--", pattern)
        self.assertEqual(result.stderr, "")
        self.assertEqual(result.returncode, 0)
        return result.stdout

    def test_group_positions_and_save_slots(self):
        # The automaton size lines follow; AutomatonSizeTests checks them.
        self.assertEqual(self.explain("(ab)").split("\n\nAutomaton")[0].splitlines(), [
            "Syntax tree  [start, end) in characters",
            "[0,4) Capture 1",
            "  [1,3) Sequence",
            "    [1,2) Char 'a'",
            "    [2,3) Char 'b'",
            "",
            "Program  5 instructions",
            "0  SAVE 0",
            "1  CHAR 'a'",
            "2  CHAR 'b'",
            "3  SAVE 1",
            "4  MATCH",
        ])

    def test_empty_tree_and_empty_branch(self):
        self.assertIn("[0,0) Empty\n\nProgram  1 instruction\n0  MATCH\n", self.explain(""))
        text = self.explain("xy|")
        self.assertIn("[0,3) Choice", text)
        self.assertIn("[3,3) Empty", text)
        self.assertIn("0  SPLIT 1 4\n1  CHAR 'x'\n2  CHAR 'y'\n3  JMP 4\n4  MATCH", text)

    def test_named_group_assertions_and_effective_flags(self):
        text = self.explain(r"(?ma)^(?P<id>[0-9])\b")
        self.assertIn("Flags  am\n", text)
        self.assertIn("Assert LINE_START", text)
        self.assertIn("Capture 1 'id'", text)
        self.assertIn("Char '0'..'9'", text)
        self.assertIn("ASSERT WORD_BOUNDARY", text)

    def test_bounded_and_unbounded_repeats_keep_their_exact_limits(self):
        text = self.explain("x{2,7}?")
        self.assertIn("[0,7) Repeat 2..7 lazy", text)
        self.assertIn("1  LOOP_CHECK 0 2..7 lazy body=2 exit=5", text)
        self.assertIn("4  JMP 1\n5  MATCH", text)
        self.assertIn("Repeat 1..unbounded greedy", self.explain("(?:q)+"))

    def test_merged_class_keeps_the_normalized_ranges(self):
        self.assertIn("Char 'a'..'b', 'z'", self.explain("a|b|z"))

    def test_huge_unicode_classes_stay_compact(self):
        text = self.explain(r"\w" * 500)
        self.assertEqual(text.count(" intervals"), 1000)  # tree and program
        self.assertLess(len(text), 500 * 100)

    def test_exactly_four_intervals_still_print_in_full(self):
        # Section 5.4 shows four disjoint ranges and abbreviates the fifth.
        # Skipping every other letter makes each interval a singleton.
        from sisyphus.explain import explain

        four = explain("[aceg]")
        self.assertIn("Char 'a', 'c', 'e', 'g'", four)
        self.assertIn("CHAR 'a', 'c', 'e', 'g'", four)
        five = explain("[acegi]")
        self.assertIn("Char 5 intervals", five)
        self.assertIn("CHAR 5 intervals", five)

    def test_control_and_non_ascii_text_cannot_change_the_terminal(self):
        pattern = "\x1b\n\u2603\U0001f600"
        first = run_raw("explain", pattern, hash_seed=1)
        second = run_raw("explain", pattern, hash_seed=42)
        for result in (first, second):
            self.assertEqual(result.returncode, 0)
            self.assertEqual(result.stderr, b"")
            text = result.stdout.decode("ascii")
            self.assertNotIn("\x1b", text)
            self.assertIn(r"[0,1) Char '\x1b'", text)
            self.assertIn(r"[1,2) Char '\n'", text)
            self.assertIn(r"[3,4) Char '\U0001f600'", text)
        self.assertEqual(first.stdout, second.stdout)

    def test_nesting_limit_needs_no_python_recursion(self):
        text = self.explain("(" * 200 + "x" + ")" * 200)
        self.assertEqual(text.count("Capture "), 200)
        self.assertIn("Program  402 instructions", text)
        self.assertIn("401  MATCH\n\nAutomaton  search: ", text)

    def test_errors_never_leak_a_partial_listing(self):
        for pattern, message in (("a|*b", "nothing to repeat"), ("(?=x)", "lookahead"),
                                 ("a" * 10001, "pattern length"),
                                 ("(" * 201 + ")" * 201, "nesting depth"),
                                 ("a?" * 4000, "program size")):
            with self.subTest(message=message):
                result = run_sisyphus("explain", pattern)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn(message, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_help_and_usage(self):
        for args in (("--help",), ("explain", "--help")):
            result = run_sisyphus(*args)
            self.assertEqual(result.returncode, 0)
            self.assertIn("explain", result.stdout)
        for args in ((), ("--stdin",), ("x", "y"), ("--json", "x")):
            result = run_sisyphus("explain", *args)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(result.stdout, "")
            self.assertIn("usage: python -m sisyphus explain", result.stderr)
        self.assertIn("Char '-'", self.explain("-"))


class AutomatonSizeTests(unittest.TestCase):
    """docs/02-product-spec.md section 5.4: explain also shows the analysis automaton's
    size. The count must be the automaton module's own, for each mode."""

    def test_state_count_matches_the_automaton_in_each_mode(self) -> None:
        from sisyphus.automaton import build_automaton
        from sisyphus.parser import parse
        from sisyphus.program import build_program

        text = explain("(a+)+$")
        for mode in ("search", "match", "fullmatch"):
            program = build_program(parse("(a+)+$"), analysis=True)
            states = len(build_automaton(program, mode).states)
            self.assertIn("Automaton  %s: %d state%s" % (mode, states, "" if states == 1 else "s"),
                          text)

    def test_automaton_over_its_limit_is_reported_not_raised(self) -> None:
        from unittest import mock

        from sisyphus.errors import AnalysisBudgetExceeded

        with mock.patch("sisyphus.explain.build_automaton",
                        side_effect=AnalysisBudgetExceeded("automaton states", 10001, 10000)):
            text = explain("ab")
        self.assertIn("Automaton  search: over the automaton states limit", text)

