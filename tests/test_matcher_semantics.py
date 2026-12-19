"""The reference matcher's matching rules, step counts and step budget.

What this module proves:

- The matcher reproduces CPython's ``re`` on every rule listed in
  docs/03-regex-dialect.md section 7, on every measured row of docs/10-experiments.md
  section 5.1, and on the rules docs/06-test-plan.md section 4.3 asks for: greedy and
  lazy forms of every quantifier, counted loops at their boundaries, capture spans
  across iterations, state restored by backtracking, the three modes, search start
  positions, anchors and word boundaries under each relevant flag, dot and newline,
  and empty patterns and texts.
- One step is one instruction dispatched, failing instructions included, and steps add
  across search start positions (docs/05-architecture.md section 5.6).
- ``budget`` is the most steps a run may take: a run needing exactly ``budget`` steps
  completes, and the run that would dispatch step ``budget + 1`` raises
  ``BudgetExceeded`` with ``steps == budget``.

Where expected values come from:

- Every match result (span and group spans) was recorded from ``re.search``,
  ``re.match`` or ``re.fullmatch`` on CPython 3.10.22, 3.12.15 and 3.14.7 on
  19 December 2026. All three agreed on every value in this file. The helper also
  re-checks each recorded value against ``re`` on the running interpreter before
  comparing it with the matcher, so a mistyped expectation fails against the oracle
  first. ``\\B`` on the empty string is deliberately absent: its result differs
  between versions (docs/03-regex-dialect.md section 6).
- Every step count is a hand calculation over the compile scheme in
  docs/05-architecture.md section 4.3 and the matcher rules in section 5.6. Each test
  lists the program and the instructions dispatched, numbered, so the count can be
  checked by reading. None was obtained by running the matcher.
"""

from __future__ import annotations

import re
import unittest
from typing import Optional, Tuple

from sisyphus import limits
from sisyphus.matcher import BudgetExceeded, run
from sisyphus.parser import parse
from sisyphus.program import build_program
from tests.support import re_flag_bits

Span = Tuple[int, int]

# A recorded result: None for no match, else (span, group spans) with None for a group
# that did not take part, mirroring m.span() and m.span(k) of re.
Expected = Optional[Tuple[Span, Tuple[Optional[Span], ...]]]

UNMATCHED_GROUP = (-1, -1)


def re_result(pattern: str, text: str, mode: str, flags: str) -> Expected:
    compiled = re.compile(pattern, re_flag_bits(flags))
    found = getattr(compiled, mode)(text)
    if found is None:
        return None
    groups = []
    for index in range(1, compiled.groups + 1):
        span = found.span(index)
        groups.append(None if span == UNMATCHED_GROUP else span)
    return found.span(), tuple(groups)


def compile_pattern(pattern: str, flags: str = ""):
    return build_program(parse(pattern, flags))


def as_expected(match) -> Expected:
    if match is None:
        return None
    return tuple(match.span), tuple(
        None if group is None else tuple(group) for group in match.groups
    )


class MatcherTestCase(unittest.TestCase):
    def assert_result(
        self,
        pattern: str,
        text: str,
        expected: Expected,
        mode: str = "search",
        flags: str = "",
    ) -> None:
        """The matcher gives ``expected``, and so does ``re`` on this interpreter."""
        self.assertEqual(
            re_result(pattern, text, mode, flags),
            expected,
            "recorded value disagrees with re for %r on %r (%s, flags %r)"
            % (pattern, text, mode, flags),
        )
        result = run(compile_pattern(pattern, flags), text, mode=mode)
        self.assertEqual(as_expected(result.match), expected)


class DialectRuleTests(MatcherTestCase):
    """One test per row of docs/03-regex-dialect.md section 7."""

    def test_alternation_is_ordered_and_first_success_wins(self):
        self.assert_result("a|ab", "ab", ((0, 1), ()))

    def test_greedy_loop_takes_all_then_gives_back(self):
        self.assert_result("a*a", "aaa", ((0, 3), ()))

    def test_lazy_loop_takes_as_little_as_possible(self):
        self.assert_result("a*?a", "aaa", ((0, 1), ()))

    def test_loop_completes_one_empty_iteration_then_stops(self):
        self.assert_result("(a*)*", "b", ((0, 0), ((0, 0),)))

    def test_lazy_loop_with_empty_capable_body_leaves_group_unset(self):
        self.assert_result("(a*)*?", "aa", ((0, 0), (None,)))

    def test_dollar_matches_before_final_newline(self):
        self.assert_result("a$", "a\n", ((0, 1), ()))

    def test_backslash_z_matches_only_at_the_very_end(self):
        self.assert_result(r"a\Z", "a\n", None)

    def test_dot_does_not_match_newline_without_flag_s(self):
        self.assert_result("a.b", "a\nb", None)

    def test_caret_in_the_middle_of_a_pattern_never_matches(self):
        for text in ("ab", "a\nb", "a^b"):
            for flags in ("", "m"):
                with self.subTest(text=text, flags=flags):
                    self.assert_result("a^b", text, None, flags=flags)

    def test_search_tries_start_positions_left_to_right(self):
        self.assert_result("b+", "abb", ((1, 3), ()))

    def test_empty_pattern_matches_empty_at_zero(self):
        self.assert_result("", "abc", ((0, 0), ()))


class EmptyIterationTests(MatcherTestCase):
    """Every row of docs/10-experiments.md section 5.1, re-measured with re.search."""

    def test_star_of_star_on_no_match_runs_one_empty_iteration(self):
        self.assert_result("(a*)*", "b", ((0, 0), ((0, 0),)))

    def test_star_of_star_runs_one_empty_iteration_after_consuming(self):
        self.assert_result("(a*)*", "aab", ((0, 2), ((2, 2),)))

    def test_star_of_empty_alternative_runs_one_empty_iteration(self):
        self.assert_result("(a|)*", "b", ((0, 0), ((0, 0),)))

    def test_greedy_star_of_lazy_star_runs_one_empty_iteration(self):
        self.assert_result("(a*?)*", "aa", ((0, 0), ((0, 0),)))

    def test_plus_of_star_makes_its_mandatory_iteration_empty(self):
        self.assert_result("(a*)+", "b", ((0, 0), ((0, 0),)))

    def test_lazy_outer_loop_extends_only_as_needed(self):
        self.assert_result("(a?)*?b", "aab", ((0, 3), ((1, 2),)))

    def test_star_of_empty_group_runs_one_empty_iteration(self):
        self.assert_result("()*", "x", ((0, 0), ((0, 0),)))

    def test_lazy_outer_loop_takes_zero_iterations_and_leaves_group_unset(self):
        self.assert_result("(a*)*?", "aa", ((0, 0), (None,)))


class BoundedLoopEmptyIterationTests(MatcherTestCase):
    """The empty-iteration rule applies to loops with an upper bound too, not only to
    * and +. Found by the M2 review: a matcher that checked the rule only for
    unbounded loops passed every other test. re gives these values on 3.10.22,
    3.11.17, 3.12.15, 3.13.16 and 3.14.7."""

    def test_counted_loop_stops_after_one_empty_iteration_at_the_same_position(self):
        # After "a", one more iteration matches () at 1; a second empty one at 1 is
        # refused although the bound would allow it, so group 1 ends as (1, 1).
        self.assert_result("(?:()|a){0,3}$", "a", ((0, 1), ((1, 1),)), mode="match")

    def test_counted_loop_rule_holds_in_fullmatch(self):
        self.assert_result("(?:()|a){0,3}", "a", ((0, 1), ((1, 1),)), mode="fullmatch")

    def test_counted_loop_rule_with_an_empty_option_after_a_capturing_one(self):
        self.assert_result(
            "(?:(b)|()|a){0,2}$", "a", ((0, 1), (None, (1, 1))), mode="match"
        )


class LoopReentryTests(MatcherTestCase):
    """Each new activation of a loop starts with no recorded iteration start.

    Found by a mutation run during M2: a matcher whose LOOP_INIT kept the previous
    activation's iteration start passed every other test. re gives this value on
    3.10.22, 3.11.17, 3.12.15, 3.13.16 and 3.14.7.
    """

    def test_inner_loop_may_iterate_empty_again_in_each_outer_iteration(self):
        # The first match found has the second outer iteration empty at 0 and the
        # third consuming the "a" from 0. In that third iteration the inner loop's
        # first iteration starts at 0, where the second outer iteration's inner loop
        # last started one. Only a fresh activation may start there, so group 1 is
        # (0, 1). A matcher that remembered the old start would refuse it and find
        # a later path where the third outer iteration captures (1, 1).
        self.assert_result(
            "((?:()|a)*){3}", "a", ((0, 1), ((0, 1), (1, 1))), mode="fullmatch"
        )


class GreedyLazyTests(MatcherTestCase):
    """Greedy against lazy for every quantifier form, on texts that separate them."""

    def test_greedy_optional_takes_the_character(self):
        self.assert_result("a?", "aa", ((0, 1), ()))

    def test_lazy_optional_skips_the_character(self):
        self.assert_result("a??", "aa", ((0, 0), ()))

    def test_lazy_optional_takes_the_character_when_the_rest_needs_it(self):
        self.assert_result("a??b", "ab", ((0, 2), ()))

    def test_greedy_star_takes_every_character(self):
        self.assert_result("a*", "aaa", ((0, 3), ()))

    def test_lazy_star_takes_nothing(self):
        self.assert_result("a*?", "aaa", ((0, 0), ()))

    def test_lazy_star_extends_until_the_rest_matches(self):
        self.assert_result("a*?b", "aab", ((0, 3), ()))

    def test_greedy_plus_takes_every_character(self):
        self.assert_result("a+", "aaa", ((0, 3), ()))

    def test_lazy_plus_takes_one_character(self):
        self.assert_result("a+?", "aaa", ((0, 1), ()))

    def test_lazy_plus_extends_until_the_rest_matches(self):
        self.assert_result("a+?b", "aaab", ((0, 4), ()))

    def test_greedy_range_takes_its_maximum(self):
        self.assert_result("a{1,3}", "aaaa", ((0, 3), ()))

    def test_lazy_range_takes_its_minimum(self):
        self.assert_result("a{1,3}?", "aaaa", ((0, 1), ()))

    def test_lazy_range_extends_until_the_rest_matches(self):
        self.assert_result("a{1,3}?b", "aab", ((0, 3), ()))

    def test_greedy_open_range_takes_every_character(self):
        self.assert_result("a{2,}", "aaaa", ((0, 4), ()))

    def test_lazy_open_range_takes_its_minimum(self):
        self.assert_result("a{2,}?", "aaaa", ((0, 2), ()))

    def test_lazy_open_range_extends_until_the_rest_matches(self):
        self.assert_result("a{2,}?b", "aaaab", ((0, 5), ()))

    def test_greedy_upper_bound_only_takes_its_maximum(self):
        self.assert_result("a{,2}", "aaa", ((0, 2), ()))

    def test_lazy_upper_bound_only_takes_nothing(self):
        self.assert_result("a{,2}?", "aaa", ((0, 0), ()))

    def test_lazy_exact_count_still_takes_the_count(self):
        self.assert_result("a{2}?", "aaa", ((0, 2), ()))


class CountedLoopTests(MatcherTestCase):
    """Counted loops at 0, 1, the minimum, the maximum, min = max, and unbounded."""

    def test_zero_count_matches_nothing(self):
        self.assert_result("a{0}", "a", ((0, 0), ()))

    def test_zero_count_after_a_character_adds_nothing(self):
        self.assert_result("ba{0}", "ba", ((0, 1), ()))

    def test_zero_count_leaves_its_group_unset(self):
        self.assert_result("(a){0}", "a", ((0, 0), (None,)))

    def test_count_of_one_takes_one_character(self):
        self.assert_result("a{1}", "aa", ((0, 1), ()))

    def test_one_below_the_minimum_does_not_match(self):
        self.assert_result("a{2,4}", "a", None, mode="fullmatch")

    def test_exactly_the_minimum_matches(self):
        self.assert_result("a{2,4}", "aa", ((0, 2), ()), mode="fullmatch")

    def test_between_minimum_and_maximum_matches(self):
        self.assert_result("a{2,4}", "aaa", ((0, 3), ()), mode="fullmatch")

    def test_exactly_the_maximum_matches(self):
        self.assert_result("a{2,4}", "aaaa", ((0, 4), ()), mode="fullmatch")

    def test_one_above_the_maximum_does_not_fullmatch(self):
        self.assert_result("a{2,4}", "aaaaa", None, mode="fullmatch")

    def test_loop_stops_at_its_maximum(self):
        self.assert_result("a{2,4}", "aaaaa", ((0, 4), ()))

    def test_exact_count_takes_exactly_that_many(self):
        self.assert_result("a{3}", "aaaa", ((0, 3), ()))

    def test_exact_count_fails_on_fewer(self):
        self.assert_result("a{3}", "aa", None)

    def test_unbounded_count_takes_every_character(self):
        self.assert_result("a{2,}", "a" * 10, ((0, 10), ()))

    def test_unbounded_count_fails_below_its_minimum(self):
        self.assert_result("a{2,}", "a", None)

    def test_exact_count_group_keeps_the_last_iteration(self):
        self.assert_result("(a){2}", "aa", ((0, 2), ((1, 2),)))

    def test_range_group_keeps_the_last_iteration_at_the_maximum(self):
        self.assert_result("(a){1,3}", "aaaa", ((0, 3), ((2, 3),)))

    def test_unbounded_group_keeps_the_last_iteration(self):
        self.assert_result("(a){2,}", "aaaa", ((0, 4), ((3, 4),)))

    def test_lazy_unbounded_group_keeps_the_last_mandatory_iteration(self):
        self.assert_result("(a){2,}?", "aaaa", ((0, 2), ((1, 2),)))

    def test_iterations_below_the_minimum_may_all_be_empty(self):
        # docs/04-theory.md section 3.1: iterations below the minimum are exempt from
        # the empty-iteration rule, so (a*){3} runs three empty rounds on "b".
        self.assert_result("(a*){3}", "b", ((0, 0), ((0, 0),)))

    def test_empty_iterations_below_an_open_minimum_are_allowed(self):
        self.assert_result("(a*){2,}", "b", ((0, 0), ((0, 0),)))

    def test_empty_iterations_below_the_minimum_follow_a_consuming_one(self):
        # Iteration 1 takes (a) at 0. Iterations 2 and 3 are below the minimum, start
        # at 1, and take the empty group, which is allowed although both start at 1.
        self.assert_result("(?:(a)|()){3}", "a", ((0, 1), ((0, 1), (1, 1))))


class CaptureTests(MatcherTestCase):
    """Captures keep the last iteration's span, and keep a group set earlier that a
    later iteration did not enter."""

    def test_plus_group_keeps_the_last_iteration(self):
        self.assert_result("(a)+", "aaa", ((0, 3), ((2, 3),)))

    def test_alternation_group_keeps_the_last_iteration(self):
        self.assert_result("(a|b)*", "ab", ((0, 2), ((1, 2),)))

    def test_group_set_in_an_earlier_iteration_survives_a_later_one_that_skipped_it(self):
        self.assert_result("(?:(a)|b)*", "ab", ((0, 2), ((0, 1),)))

    def test_inner_group_keeps_an_earlier_iteration_while_outer_group_moves_on(self):
        self.assert_result("((a)|b)+", "ab", ((0, 2), ((1, 2), (0, 1))))

    def test_each_alternative_group_keeps_its_own_last_iteration(self):
        self.assert_result("(?:(a)|(b))*", "ab", ((0, 2), ((0, 1), (1, 2))))

    def test_alternative_groups_in_the_opposite_order(self):
        self.assert_result("(?:(a)|(b))*", "ba", ((0, 2), ((1, 2), (0, 1))))

    def test_nested_groups_keep_their_own_last_iterations(self):
        self.assert_result("((a)|(b))*", "aba", ((0, 3), ((2, 3), (2, 3), (1, 2))))

    def test_group_in_an_alternative_not_taken_is_unset(self):
        self.assert_result("(a)|b", "b", ((0, 1), (None,)))

    def test_optional_group_set_earlier_survives_an_iteration_that_skipped_it(self):
        self.assert_result("(?:x(a)?)+y", "xaxy", ((0, 4), ((1, 2),)))


class BacktrackingTests(MatcherTestCase):
    """Backtracking restores captures and loop counts: each pattern fails deep on its
    preferred path and succeeds on a later one."""

    def test_nested_plus_followed_by_a_character(self):
        self.assert_result("(a+)+b", "aaab", ((0, 4), ((0, 3),)))

    def test_capture_from_a_failed_outer_iteration_is_undone(self):
        # The preferred path tries a second outer iteration capturing (2, 3), fails on
        # "ab", and the match is found with one iteration over "aa".
        self.assert_result("(a+)+ab", "aaab", ((0, 4), ((0, 2),)))

    def test_capture_from_an_abandoned_alternative_is_undone(self):
        # (a) captures (0, 1) first; c then fails at "b", and the loop retries with
        # ab, which captures nothing, so group 1 must be unset again.
        self.assert_result("(?:(a)|ab)+c", "abc", ((0, 3), (None,)))

    def test_capture_undone_when_a_later_character_fails(self):
        self.assert_result("(?:(a)b|ac)", "ac", ((0, 2), (None,)))

    def test_inner_loop_count_restored_when_the_first_iteration_gives_back(self):
        # First iteration takes "aaa", second finds one "a" only; backtracking returns
        # the first to "aa" and the second takes "aa".
        self.assert_result("(a{2,3}){2}x", "aaaax", ((0, 5), ((2, 4),)))

    def test_inner_loop_count_kept_when_both_iterations_fit(self):
        self.assert_result("(a{2,3}){2}x", "aaaaax", ((0, 6), ((3, 5),)))

    def test_inner_loop_takes_its_maximum_twice(self):
        self.assert_result("(a{2,3}){2}x", "aaaaaax", ((0, 7), ((3, 6),)))

    def test_backtracking_into_a_first_alternative_then_a_second(self):
        self.assert_result("(?:a|ab)(?:c|bcd)(d*)", "abcd", ((0, 4), ((4, 4),)))

    def test_groups_of_a_failed_alternative_are_unset(self):
        self.assert_result("(a*)b|(a*)c", "aac", ((0, 3), (None, (0, 2))))

    def test_both_groups_after_backtracking_into_the_second_alternative(self):
        self.assert_result("(a|ab)(c|bcd)", "abcd", ((0, 4), ((0, 1), (1, 4))))

    def test_first_alternative_group_kept_when_it_succeeds(self):
        self.assert_result("(?:(a)|a)b", "ab", ((0, 2), ((0, 1),)))

    def test_exhausted_left_alternative_leaves_its_group_unset(self):
        # docs/10-experiments.md section 6: the left side fails on every split of the
        # a's before the right side matches.
        self.assert_result("(a+)+b|a*c", "aaac", ((0, 4), (None,)))


class ModeTests(MatcherTestCase):
    """The three modes on the same pattern and text, where they differ."""

    def test_search_on_alternation_takes_the_first_option(self):
        self.assert_result("a|ab", "ab", ((0, 1), ()), mode="search")

    def test_match_on_alternation_takes_the_first_option(self):
        self.assert_result("a|ab", "ab", ((0, 1), ()), mode="match")

    def test_fullmatch_backtracks_into_the_second_option(self):
        self.assert_result("a|ab", "ab", ((0, 2), ()), mode="fullmatch")

    def test_search_finds_a_later_start(self):
        self.assert_result("b", "ab", ((1, 2), ()), mode="search")

    def test_match_does_not_try_a_later_start(self):
        self.assert_result("b", "ab", None, mode="match")

    def test_fullmatch_does_not_try_a_later_start(self):
        self.assert_result("b", "ab", None, mode="fullmatch")

    def test_match_accepts_a_prefix(self):
        self.assert_result("a", "ab", ((0, 1), ()), mode="match")

    def test_fullmatch_rejects_a_prefix(self):
        self.assert_result("a", "ab", None, mode="fullmatch")

    def test_match_with_a_greedy_loop_stops_where_the_loop_stops(self):
        self.assert_result("a*", "aab", ((0, 2), ()), mode="match")

    def test_fullmatch_with_a_greedy_loop_fails_on_a_tail(self):
        self.assert_result("a*", "aab", None, mode="fullmatch")

    def test_match_with_a_lazy_loop_matches_empty(self):
        self.assert_result("a*?", "aaa", ((0, 0), ()), mode="match")

    def test_fullmatch_extends_a_lazy_loop_to_the_end(self):
        self.assert_result("a*?", "aaa", ((0, 3), ()), mode="fullmatch")

    def test_fullmatch_extends_a_lazy_loop_and_takes_an_optional(self):
        self.assert_result("a*?b?", "aab", ((0, 3), ()), mode="fullmatch")

    def test_match_accepts_dollar_before_final_newline(self):
        self.assert_result("a$", "a\n", ((0, 1), ()), mode="match")

    def test_fullmatch_requires_the_end_even_after_dollar(self):
        self.assert_result("a$", "a\n", None, mode="fullmatch")

    def test_run_defaults_to_search(self):
        self.assertEqual(re_result("b", "ab", "search", ""), ((1, 2), ()))
        result = run(compile_pattern("b"), "ab")
        self.assertEqual(as_expected(result.match), ((1, 2), ()))


class SearchStartTests(MatcherTestCase):
    def test_search_returns_the_leftmost_match_not_the_first_alternative(self):
        self.assert_result("b|ab", "cab", ((1, 3), ()))

    def test_search_returns_an_empty_match_at_zero(self):
        self.assert_result("x*", "ab", ((0, 0), ()))

    def test_search_tries_the_position_after_the_last_character(self):
        self.assert_result("$", "ab", ((2, 2), ()))

    def test_search_restarts_after_a_partial_match(self):
        self.assert_result("ab", "aab", ((1, 3), ()))

    def test_search_finds_a_match_at_the_last_character(self):
        self.assert_result("b", "aab", ((2, 3), ()))

    def test_search_without_any_match(self):
        self.assert_result("b", "aa", None)


class LineAnchorTests(MatcherTestCase):
    """^ $ \\A \\Z in each mode and under flags m, s and x."""

    def test_caret_does_not_match_after_the_start(self):
        self.assert_result("^a", "ba", None)

    def test_caret_under_m_matches_after_a_newline(self):
        self.assert_result("^a", "b\na", ((2, 3), ()), flags="m")

    def test_caret_under_m_matches_at_the_start_first(self):
        self.assert_result("^", "a\nb", ((0, 0), ()), flags="m")

    def test_caret_under_m_in_match_mode_stays_at_zero(self):
        self.assert_result("^b", "a\nb", None, mode="match", flags="m")

    def test_caret_under_m_in_fullmatch_mode(self):
        self.assert_result("^a", "a", ((0, 1), ()), mode="fullmatch", flags="m")

    def test_backslash_a_under_m_matches_only_at_the_start(self):
        self.assert_result(r"\Aa", "b\na", None, flags="m")

    def test_backslash_a_under_m_ignores_a_line_start(self):
        self.assert_result(r"\Ab", "a\nb", None, flags="m")

    def test_backslash_a_in_match_mode(self):
        self.assert_result(r"\Aa", "a", ((0, 1), ()), mode="match")

    def test_dollar_does_not_match_before_an_inner_newline(self):
        self.assert_result("a$", "a\nb", None)

    def test_dollar_under_m_matches_before_an_inner_newline(self):
        self.assert_result("a$", "a\nb", ((0, 1), ()), flags="m")

    def test_dollar_does_not_match_before_a_newline_that_is_not_last(self):
        self.assert_result("a$", "a\n\n", None)

    def test_dollar_under_m_matches_before_any_newline(self):
        self.assert_result("a$", "a\n\n", ((0, 1), ()), flags="m")

    def test_dollar_alone_is_found_before_the_final_newline(self):
        self.assert_result("$", "a\n", ((1, 1), ()))

    def test_dollar_alone_under_m_is_found_before_an_inner_newline(self):
        self.assert_result("$", "a\nb", ((1, 1), ()), flags="m")

    def test_dollar_in_match_mode_fails_away_from_the_end(self):
        self.assert_result("$", "a\n", None, mode="match")

    def test_dollar_under_m_in_fullmatch_still_needs_the_end(self):
        self.assert_result("a$", "a\n", None, mode="fullmatch", flags="m")

    def test_caret_dollar_under_m_matches_after_the_final_newline(self):
        self.assert_result("^$", "a\n", ((2, 2), ()), flags="m")

    def test_caret_dollar_under_m_finds_a_middle_line(self):
        self.assert_result("^a$", "b\na\nc", ((2, 3), ()), flags="m")

    def test_backslash_z_alone_is_found_at_the_end(self):
        self.assert_result(r"\Z", "a\n", ((2, 2), ()))

    def test_backslash_z_under_m_still_ignores_a_final_newline(self):
        self.assert_result(r"a\Z", "a\n", None, flags="m")

    def test_backslash_z_in_match_mode_fails_before_a_final_newline(self):
        self.assert_result(r"a\Z", "a\n", None, mode="match")

    def test_backslash_z_in_fullmatch_mode(self):
        self.assert_result(r"a\Z", "a", ((0, 1), ()), mode="fullmatch")

    def test_dollar_under_s_still_matches_before_final_newline(self):
        self.assert_result("^.$", "\n", ((0, 1), ()), flags="ms")

    def test_dollar_under_x_matches_before_final_newline(self):
        self.assert_result("a $", "a\n", ((0, 1), ()), flags="x")


class WordBoundaryTests(MatcherTestCase):
    r"""\b and \B in each mode, with Unicode and ASCII word characters."""

    def test_word_boundary_fails_between_two_word_characters(self):
        self.assert_result(r"\bb", "ab", None)

    def test_word_boundary_matches_after_a_space(self):
        self.assert_result(r"\bb", "a b", ((2, 3), ()))

    def test_word_boundary_matches_at_the_start_of_a_word_text(self):
        self.assert_result(r"\b", "ab", ((0, 0), ()))

    def test_word_boundary_is_found_where_the_first_word_starts(self):
        self.assert_result(r"\b", "  ab", ((2, 2), ()))

    def test_word_boundary_matches_before_a_newline(self):
        self.assert_result(r"a\b", "a\n", ((0, 1), ()))

    def test_word_boundary_at_the_end_in_fullmatch_mode(self):
        self.assert_result(r"a\b", "a", ((0, 1), ()), mode="fullmatch")

    def test_word_boundary_never_matches_the_empty_text(self):
        # Same result on 3.10, 3.12 and 3.14; only \B on the empty text changed.
        self.assert_result(r"\b", "", None)

    def test_not_word_boundary_matches_between_word_characters(self):
        self.assert_result(r"a\B", "ab", ((0, 1), ()))

    def test_not_word_boundary_fails_before_a_space(self):
        self.assert_result(r"a\B", "a ", None)

    def test_not_word_boundary_is_found_inside_a_word(self):
        self.assert_result(r"\B", "ab", ((1, 1), ()))

    def test_not_word_boundary_fails_on_a_one_letter_word(self):
        self.assert_result(r"\B", "a", None)

    def test_not_word_boundary_in_match_mode(self):
        self.assert_result(r"a\B", "ab", ((0, 1), ()), mode="match")

    def test_not_word_boundary_in_fullmatch_mode_fails_at_the_end(self):
        self.assert_result(r"a\B", "ab", None, mode="fullmatch")

    def test_unicode_letter_is_a_word_character_by_default(self):
        self.assert_result("a\\b", "a\u00e9", None)

    def test_unicode_letter_is_not_a_word_character_under_a(self):
        self.assert_result("a\\b", "a\u00e9", ((0, 1), ()), flags="a")

    def test_unicode_letter_under_a_in_match_mode(self):
        self.assert_result("a\\b", "a\u00e9", ((0, 1), ()), mode="match", flags="a")

    def test_unicode_letter_starts_a_word_by_default(self):
        self.assert_result(r"\b\w", "\u00e9", ((0, 1), ()))

    def test_unicode_letter_starts_no_word_under_a(self):
        self.assert_result(r"\b\w", "\u00e9", None, flags="a")


class DotTests(MatcherTestCase):
    def test_dot_does_not_match_a_lone_newline(self):
        self.assert_result(".", "\n", None)

    def test_dot_under_s_matches_newline(self):
        self.assert_result(".", "\n", ((0, 1), ()), flags="s")

    def test_dot_under_s_matches_newline_inside_a_pattern(self):
        self.assert_result("a.b", "a\nb", ((0, 3), ()), flags="s")

    def test_dot_matches_carriage_return(self):
        self.assert_result("a.b", "a\rb", ((0, 3), ()))

    def test_dot_matches_one_astral_character(self):
        self.assert_result(".", "\U0001f600", ((0, 1), ()))

    def test_dot_star_stops_at_a_newline(self):
        self.assert_result(".*", "ab\ncd", ((0, 2), ()))

    def test_dot_star_under_s_runs_past_a_newline(self):
        self.assert_result(".*", "ab\ncd", ((0, 5), ()), flags="s")


class VerboseFlagTests(MatcherTestCase):
    def test_space_is_ignored_under_x(self):
        self.assert_result("a b", "ab", ((0, 2), ()), flags="x")

    def test_space_is_literal_without_x(self):
        self.assert_result("a b", "ab", None)

    def test_escaped_space_is_literal_under_x(self):
        self.assert_result("a\\ b", "a b", ((0, 3), ()), flags="x")

    def test_comment_is_ignored_under_x(self):
        self.assert_result("a#c\nb", "ab", ((0, 2), ()), flags="x")

    def test_space_in_a_class_is_literal_under_x(self):
        self.assert_result("[ ]", "a b", ((1, 2), ()), flags="x")


class EmptyInputTests(MatcherTestCase):
    """Empty pattern and empty text, in every mode."""

    MODES = ("search", "match", "fullmatch")

    def test_empty_pattern_matches_empty_text(self):
        for mode in self.MODES:
            with self.subTest(mode=mode):
                self.assert_result("", "", ((0, 0), ()), mode=mode)

    def test_empty_pattern_matches_empty_prefix_in_search_and_match(self):
        for mode in ("search", "match"):
            with self.subTest(mode=mode):
                self.assert_result("", "ab", ((0, 0), ()), mode=mode)

    def test_empty_pattern_does_not_fullmatch_a_nonempty_text(self):
        self.assert_result("", "ab", None, mode="fullmatch")

    def test_star_matches_empty_text(self):
        for mode in self.MODES:
            with self.subTest(mode=mode):
                self.assert_result("a*", "", ((0, 0), ()), mode=mode)

    def test_character_does_not_match_empty_text(self):
        for mode in self.MODES:
            with self.subTest(mode=mode):
                self.assert_result("a", "", None, mode=mode)

    def test_anchors_all_hold_on_empty_text(self):
        for pattern in ("^", "$", r"\A\Z"):
            for mode in self.MODES:
                with self.subTest(pattern=pattern, mode=mode):
                    self.assert_result(pattern, "", ((0, 0), ()), mode=mode)


class StepCountTests(MatcherTestCase):
    """Step counts derived by hand. One step is one instruction dispatched, whether it
    succeeds or fails; backtracking itself is free; search steps add across start
    positions (docs/05-architecture.md section 5.6). Programs follow the compile scheme
    of section 4.3; each comment lists the program, then the dispatches in order."""

    def assert_steps(
        self, pattern: str, text: str, mode: str, steps: int, expected: Expected
    ) -> None:
        self.assertEqual(re_result(pattern, text, mode, ""), expected)
        result = run(compile_pattern(pattern), text, mode=mode)
        self.assertEqual(as_expected(result.match), expected)
        self.assertEqual(result.steps, steps)

    def test_single_character_costs_char_and_match(self):
        # 0 CHAR a; 1 MATCH.
        # 1 CHAR a (pos 0 -> 1), 2 MATCH.
        self.assert_steps("a", "a", "match", 2, ((0, 1), ()))

    def test_failed_start_position_still_costs_its_dispatches(self):
        # 0 CHAR b; 1 MATCH.
        # Start 0: 1 CHAR b fails on "a".
        # Start 1: 2 CHAR b (1 -> 2), 3 MATCH.
        self.assert_steps("b", "ab", "search", 3, ((1, 2), ()))

    def test_loop_at_its_maximum_goes_to_the_exit_without_a_choice(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, min 0, max 1, greedy, body 2, exit 5;
        # 2 LOOP_ITER 0; 3 CHAR a; 4 JMP 1; 5 CHAR b; 6 MATCH.
        # 1 LOOP_INIT, 2 LOOP_CHECK (count 0: push exit 5 at 0, go to body),
        # 3 LOOP_ITER (count 1), 4 CHAR a (0 -> 1), 5 JMP, 6 LOOP_CHECK (count 1 is
        # the maximum: exit, nothing pushed), 7 CHAR b fails at the end; backtrack to
        # 5 at 0: 8 CHAR b fails on "a"; no choice left. Found by the M2 review: a
        # matcher that also pushed a choice at the maximum took 9.
        self.assert_steps("a?b", "a", "match", 8, None)

    def test_search_without_a_match_costs_every_start_including_the_end(self):
        # 0 CHAR b; 1 MATCH.
        # Start 0: 1 CHAR b fails. Start 1: 2 CHAR b fails. Start 2: 3 CHAR b fails at
        # the end of input.
        self.assert_steps("b", "aa", "search", 3, None)

    def test_failed_assertion_costs_a_step_at_every_start(self):
        # 0 CHAR a; 1 ASSERT EOS; 2 MATCH.
        # Start 0: 1 CHAR a (0 -> 1), 2 ASSERT EOS fails (position 1 of 2).
        # Start 1: 3 CHAR a fails on "\n". Start 2: 4 CHAR a fails at the end.
        self.assert_steps(r"a\Z", "a\n", "search", 4, None)

    def test_capture_group_costs_two_saves(self):
        # 0 SAVE 0; 1 CHAR a; 2 SAVE 1; 3 MATCH.
        # 1 SAVE 0, 2 CHAR a, 3 SAVE 1, 4 MATCH.
        self.assert_steps("(a)", "a", "match", 4, ((0, 1), ((0, 1),)))

    def test_alternation_costs_the_failed_first_option(self):
        # CPython keeps `ab|cd` a BRANCH (re._parser dump: BRANCH, LITERAL a,
        # LITERAL b, OR, LITERAL c, LITERAL d): no common first item, and the options
        # are not single characters, so neither rewrite of _parse_sub applies.
        # 0 SPLIT 1, 4; 1 CHAR a; 2 CHAR b; 3 JMP 6; 4 CHAR c; 5 CHAR d; 6 MATCH.
        # 1 SPLIT (push 4), 2 CHAR a fails on "c", backtrack to 4,
        # 3 CHAR c (0 -> 1), 4 CHAR d (1 -> 2), 5 MATCH.
        self.assert_steps("ab|cd", "cd", "match", 5, ((0, 2), ()))

    def test_single_character_options_cost_one_char(self):
        # CPython turns `a|b` into one set (re._parser dump: IN, LITERAL a,
        # LITERAL b), so there is no choice to pay for.
        # 0 CHAR [ab]; 1 MATCH.
        # 1 CHAR [ab] (0 -> 1), 2 MATCH.
        self.assert_steps("a|b", "b", "match", 2, ((0, 1), ()))

    def test_greedy_star_costs_the_failed_extra_iteration(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 0, None, greedy, 2, 5; 2 LOOP_ITER 0;
        # 3 CHAR a; 4 JMP 1; 5 MATCH.
        # 1 LOOP_INIT. 2 LOOP_CHECK (push 5 at 0), 3 LOOP_ITER (start 0), 4 CHAR a
        # (0 -> 1), 5 JMP. 6 LOOP_CHECK (push 5 at 1), 7 LOOP_ITER (start 1), 8 CHAR a
        # (1 -> 2), 9 JMP. 10 LOOP_CHECK (push 5 at 2), 11 LOOP_ITER (start 2 differs
        # from 1, allowed), 12 CHAR a fails at the end, backtrack to 5 at 2, 13 MATCH.
        self.assert_steps("a*", "aa", "match", 13, ((0, 2), ()))

    def test_lazy_star_costs_only_the_exit(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 0, None, lazy, 2, 5; 2 LOOP_ITER 0;
        # 3 CHAR a; 4 JMP 1; 5 MATCH.
        # 1 LOOP_INIT, 2 LOOP_CHECK (go to 5, push 2), 3 MATCH.
        self.assert_steps("a*?", "aa", "match", 3, ((0, 0), ()))

    def test_lazy_star_costs_each_extension(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 0, None, lazy, 2, 5; 2 LOOP_ITER 0;
        # 3 CHAR a; 4 JMP 1; 5 CHAR b; 6 MATCH.
        # 1 LOOP_INIT, 2 LOOP_CHECK (go to 5, push 2 at 0), 3 CHAR b fails on "a",
        # backtrack to 2 at 0. 4 LOOP_ITER (start 0), 5 CHAR a (0 -> 1), 6 JMP,
        # 7 LOOP_CHECK (go to 5, push 2 at 1), 8 CHAR b (1 -> 2), 9 MATCH.
        self.assert_steps("a*?b", "ab", "match", 9, ((0, 2), ()))

    def test_counted_loop_costs_a_check_per_iteration_and_one_to_exit(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 2, 2, greedy, 2, 5; 2 LOOP_ITER 0;
        # 3 CHAR a; 4 JMP 1; 5 MATCH.
        # 1 LOOP_INIT. 2 LOOP_CHECK (count 0 < min), 3 LOOP_ITER (count 1), 4 CHAR a,
        # 5 JMP. 6 LOOP_CHECK (count 1 < min), 7 LOOP_ITER (count 2), 8 CHAR a, 9 JMP.
        # 10 LOOP_CHECK (count 2 = max, exit), 11 MATCH.
        self.assert_steps("a{2}", "aa", "match", 11, ((0, 2), ()))

    def test_refused_empty_iteration_costs_its_loop_iter(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0, 0, None, greedy, 2, 11; 2 LOOP_ITER 0;
        # 3 SAVE 0; 4 LOOP_INIT 1; 5 LOOP_CHECK 1, 0, None, greedy, 6, 9;
        # 6 LOOP_ITER 1; 7 CHAR a; 8 JMP 5; 9 SAVE 1; 10 JMP 1; 11 MATCH.
        # 1 LOOP_INIT 0. 2 LOOP_CHECK 0 (push 11 at 0). 3 LOOP_ITER 0 (start 0,
        # count 1). 4 SAVE 0. 5 LOOP_INIT 1. 6 LOOP_CHECK 1 (push 9 at 0).
        # 7 LOOP_ITER 1. 8 CHAR a fails on "b", backtrack to 9 at 0. 9 SAVE 1. 10 JMP.
        # 11 LOOP_CHECK 0 (push 11 at 0). 12 LOOP_ITER 0 fails: position 0 is the last
        # iteration start. Backtrack to 11 at 0, captures kept. 13 MATCH.
        self.assert_steps("(a*)*", "b", "match", 13, ((0, 0), ((0, 0),)))

    def test_fullmatch_success_costs_the_rejected_match(self):
        # CPython keeps `.|ab` a BRANCH (re._parser dump: BRANCH, ANY, OR, LITERAL a,
        # LITERAL b): the first items differ and the second option is two items.
        # `.` is the set of everything but "\n".
        # 0 SPLIT 1, 3; 1 CHAR .; 2 JMP 5; 3 CHAR a; 4 CHAR b; 5 MATCH.
        # 1 SPLIT (push 3), 2 CHAR . (0 -> 1), 3 JMP, 4 MATCH fails (position 1 of 2),
        # backtrack to 3 at 0. 5 CHAR a, 6 CHAR b (1 -> 2), 7 MATCH.
        self.assert_steps(".|ab", "ab", "fullmatch", 7, ((0, 2), ()))

    def test_fullmatch_success_after_a_factored_first_item(self):
        # CPython factors the common `a` out of `a|ab` (re._parser dump: LITERAL a,
        # BRANCH, OR, LITERAL b), so the rejected match no longer re-reads the a.
        # 0 CHAR a; 1 SPLIT 2, 3; 2 JMP 4; 3 CHAR b; 4 MATCH.
        # 1 CHAR a (0 -> 1), 2 SPLIT (push 3), 3 JMP, 4 MATCH fails (position 1 of 2),
        # backtrack to 3 at 1. 5 CHAR b (1 -> 2), 6 MATCH.
        self.assert_steps("a|ab", "ab", "fullmatch", 6, ((0, 2), ()))

    def test_fullmatch_failure_costs_every_rejected_match(self):
        # Same program as `.|ab` above, on "abc". 1 SPLIT, 2 CHAR ., 3 JMP, 4 MATCH
        # fails (position 1 of 3), backtrack to 3 at 0. 5 CHAR a, 6 CHAR b, 7 MATCH
        # fails (position 2 of 3). Nothing left to backtrack to.
        self.assert_steps(".|ab", "abc", "fullmatch", 7, None)

    def test_search_adds_steps_of_a_partial_first_start(self):
        # 0 CHAR a; 1 CHAR b; 2 MATCH.
        # Start 0: 1 CHAR a (0 -> 1), 2 CHAR b fails on "a".
        # Start 1: 3 CHAR a (1 -> 2), 4 CHAR b (2 -> 3), 5 MATCH.
        self.assert_steps("ab", "aab", "search", 5, ((1, 3), ()))


class BudgetTests(MatcherTestCase):
    """``budget`` is the most steps a run may take (docs/05-architecture.md section
    5.6). Step totals are the hand derivations in StepCountTests."""

    def test_search_reuses_its_state_across_start_positions(self):
        # Found by the M2 review: search allocated fresh capture slots and loop tables
        # at every start position, uncounted work proportional to the number of
        # groups and loops, so this pattern (3,333 groups and loops) ran about 20 times
        # slower per step. The program begins with CHAR x, which fails at each of the
        # 20,001 start positions of the text, one step each.
        program = compile_pattern("x" + "()*" * 3333)
        result = run(program, "y" * 20000, mode="search")
        self.assertIsNone(result.match)
        self.assertEqual(result.steps, 20001)

    def test_negative_budget_is_refused(self):
        with self.assertRaises(ValueError):
            run(compile_pattern("a"), "a", mode="match", budget=-1)

    # a* on "aa" in match mode: 13 steps, see
    # StepCountTests.test_greedy_star_costs_the_failed_extra_iteration.
    STAR_STEPS = 13
    # ab searched in "aab": 2 steps at start 0, then 3 at start 1, 5 in all.
    SEARCH_STEPS = 5
    # b searched in "aa": one step at each of starts 0, 1 and 2, no match.
    FAILING_SEARCH_STEPS = 3

    def test_run_needing_exactly_the_budget_completes(self):
        result = run(compile_pattern("a*"), "aa", mode="match", budget=self.STAR_STEPS)
        self.assertEqual(as_expected(result.match), ((0, 2), ()))
        self.assertEqual(result.steps, self.STAR_STEPS)

    def test_run_one_step_over_the_budget_raises_with_steps_equal_to_budget(self):
        budget = self.STAR_STEPS - 1
        with self.assertRaises(BudgetExceeded) as caught:
            run(compile_pattern("a*"), "aa", mode="match", budget=budget)
        self.assertEqual(caught.exception.steps, budget)

    def test_failing_search_needing_exactly_the_budget_returns_no_match(self):
        result = run(
            compile_pattern("b"), "aa", mode="search", budget=self.FAILING_SEARCH_STEPS
        )
        self.assertIsNone(result.match)
        self.assertEqual(result.steps, self.FAILING_SEARCH_STEPS)

    def test_failing_search_one_step_short_raises_on_the_last_start(self):
        # Starts 0 and 1 use one step each; start 2 would dispatch step 3.
        budget = self.FAILING_SEARCH_STEPS - 1
        with self.assertRaises(BudgetExceeded) as caught:
            run(compile_pattern("b"), "aa", mode="search", budget=budget)
        self.assertEqual(caught.exception.steps, budget)

    def test_search_needing_exactly_the_budget_completes(self):
        result = run(
            compile_pattern("ab"), "aab", mode="search", budget=self.SEARCH_STEPS
        )
        self.assertEqual(as_expected(result.match), ((1, 3), ()))
        self.assertEqual(result.steps, self.SEARCH_STEPS)

    def test_budget_is_not_reset_at_a_later_start_position(self):
        # Start 0 uses steps 1 and 2. Start 1 dispatches CHAR a as step 3; its CHAR b
        # would be step 4.
        with self.assertRaises(BudgetExceeded) as caught:
            run(compile_pattern("ab"), "aab", mode="search", budget=3)
        self.assertEqual(caught.exception.steps, 3)

    def test_budget_runs_out_on_the_final_match_of_a_later_start(self):
        # Steps 1 to 4 as above; MATCH at start 1 would be step 5.
        with self.assertRaises(BudgetExceeded) as caught:
            run(compile_pattern("ab"), "aab", mode="search", budget=4)
        self.assertEqual(caught.exception.steps, 4)

    def test_budget_runs_out_between_start_positions(self):
        # Start 0 uses steps 1 and 2 and fails; the first dispatch at start 1 would be
        # step 3.
        with self.assertRaises(BudgetExceeded) as caught:
            run(compile_pattern("ab"), "aab", mode="search", budget=2)
        self.assertEqual(caught.exception.steps, 2)

    def test_default_budget_is_max_steps_per_run(self):
        # (a+)+b on 30 a's in match mode has at least one failing path per way of
        # splitting all 30 a's into non-empty runs, 2**29 of them (docs/04-theory.md
        # section 1), and each path dispatches at least the CHAR b that fails. That is
        # far more than MAX_STEPS_PER_RUN, so the run must stop exactly at the default
        # limit.
        with self.assertRaises(BudgetExceeded) as caught:
            run(compile_pattern("(a+)+b"), "a" * 30, mode="match")
        self.assertEqual(caught.exception.steps, limits.MAX_STEPS_PER_RUN)


if __name__ == "__main__":
    unittest.main()
