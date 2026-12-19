"""The automaton T: ``build_automaton`` and ``count_consumptions`` in
``sisyphus.automaton`` produce exactly what docs/05-architecture.md sections 4.4 and 5.2
prescribe for small patterns.

What this module proves:

- On the hand-checked patterns of docs/06-test-plan.md section 4.4, T has exactly the
  expected states (instruction, effective set, copy), the expected initial entries and
  the expected transitions per state, in priority order, with their labels.
- Copies preserve path multiplicity: ``(a+)+`` and ``(a*)*`` get two copies of their
  ``a`` state, ``a+`` and ``(a|<only a>)*`` none.
- The empty-iteration pruning of the epsilon walk terminates on nested empty loops and
  gives the exact number of epsilon paths where it can be counted by hand.
- Assertions narrow the previous and next character as the table in section 5.2 says,
  for ``^``, ``$``, ``\\Z``, ``\\b``, ``\\B`` and multiline ``^``.
- Accepts, search mode's ``RETRY`` state, the two budgets (``MAX_EPSILON_PATHS`` and
  ``MAX_AUTOMATON_STATES``, one below or at and one above) and determinism.
- ``count_consumptions`` on T counts the paths section 4.4 defines.

Where expected values come from: every one is a hand trace of the epsilon walk of
section 5.2 over the program listing in the comment beside it. The listings follow the
compile scheme of section 4.3 (tests/test_program.py checks the exact form; for patterns
without counted loops the analysis form is the same). States are named by the position
of their ``CHAR`` among the program's ``CHAR`` instructions, not by address, so a
listing that differs only in non-consuming instructions does not change the
expectations. Counts are hand-counted paths of T; where the reference matcher's count is
also given, it was traced by hand over the matcher rules of section 5.6. Nothing here
was obtained by running ``sisyphus.automaton``.

Walk notation in comments: ``B`` is a loop's body branch, ``E`` its exit, ``dead`` a
path cut by the empty-iteration rule or an assertion, ``#k`` the k-th arrival at one key
from one source.
"""

from __future__ import annotations

import collections
import unittest
from unittest import mock
from typing import Dict, List, Optional, Tuple

from sisyphus import limits
from sisyphus.automaton import Accept, build_automaton, count_consumptions
from sisyphus.charset import MAX_CODE_POINT, CharSet
from sisyphus.errors import AnalysisBudgetExceeded, SisyphusError
from sisyphus.parser import parse
from sisyphus.program import CHAR, Program, build_program

SET_A = CharSet.of("a")
SET_B = CharSet.of("b")
SET_C = CharSet.of("c")
SET_X = CharSet.of("x")
NEWLINE = CharSet.of("\n")
SPACE = CharSet.of(" ")
ANY = CharSet.range(0, MAX_CODE_POINT)
DOT = NEWLINE.negate()

# Alternations of single characters. CPython's _parse_sub (sre_parse.py in 3.9,
# re/_parser.py from 3.11) rewrites an alternation whose options all start with the
# same item by factoring that item out ('a|a' is 'a' then two empty options), and one
# whose options are each one literal or one non-negated class into one class ('a|b'
# is '[ab]'); the parser does the same. A negated class is neither merged nor equal to
# a literal, so these two match only 'a' and only 'b' and stay options of their own:
# 0x60 is '`', 0x62 is 'b', 0x61 is 'a', 0x63 is 'c'. Checked with
# re._parser.parse(pattern).dump(), which keeps a BRANCH for each pattern below that
# uses them.
ONLY_A = "[^\\x00-\\x60\\x62-\\U0010ffff]"
ONLY_B = "[^\\x00-\\x61\\x63-\\U0010ffff]"

RETRY_NAME = "RETRY"
# The search-mode RETRY state in the canonical form: no instruction, set ANY, copy 1.
RETRY = (RETRY_NAME, ANY, 1)

# A state in the canonical form: (position of its CHAR among the program's CHARs,
# effective set, copy).
Key = Tuple[object, CharSet, int]


def state(char_index: int, charset: CharSet, copy: int = 1) -> Key:
    return (char_index, charset, copy)


def analysis_program(pattern: str, flags: str = "") -> Program:
    return build_program(parse(pattern, flags), analysis=True)


def char_addresses(program: Program) -> List[int]:
    return [
        address
        for address, instruction in enumerate(program.instructions)
        if instruction[0] == CHAR
    ]


def canonical(automaton, program: Program) -> dict:
    """T with state ids replaced by keys, so that a test does not depend on the
    breadth-first numbering. Accepts are compared as sets here, to keep each case
    short; docs/05-architecture.md section 4.4 also fixes their order and multiplicity
    (one entry per epsilon path, in priority order), and ``AcceptOrderTests`` checks
    that on cases chosen for it."""
    addresses = char_addresses(program)

    def key(state_id: int) -> Key:
        found = automaton.states[state_id]
        if found.instruction is None:
            return (RETRY_NAME, found.charset, found.copy)
        return (addresses.index(found.instruction), found.charset, found.copy)

    edges = {}
    accepts = {}
    for state_id in range(len(automaton.states)):
        edges[key(state_id)] = [
            (key(transition.target), transition.label)
            for transition in automaton.transitions[state_id]
        ]
        accepts[key(state_id)] = {
            (accept.label, accept.next_chars, accept.at_end)
            for accept in automaton.accepts[state_id]
        }
    return {
        "initial": [key(state_id) for state_id in automaton.initial],
        "edges": edges,
        "accepts": accepts,
        "initial_accepts": {
            (accept.label, accept.next_chars, accept.at_end)
            for accept in automaton.initial_accepts
        },
        "retry": None if automaton.retry is None else key(automaton.retry),
    }


def is_subset(inner: CharSet, outer: CharSet) -> bool:
    return inner.intersect(outer) == inner


class AutomatonTestCase(unittest.TestCase):
    def build(self, pattern: str, mode: str = "match", flags: str = ""):
        program = analysis_program(pattern, flags)
        automaton = build_automaton(program, mode)
        self.check_invariants(automaton, program)
        return automaton, program

    def check_invariants(self, automaton, program: Program) -> None:
        """Properties section 4.4 and 5.2 state for every T."""
        count = len(automaton.states)
        self.assertEqual(len(automaton.transitions), count)
        self.assertEqual(len(automaton.accepts), count)
        keys = [(s.instruction, s.charset, s.copy) for s in automaton.states]
        self.assertEqual(len(set(keys)), count, "two states share a key")
        copies: Dict[tuple, List[int]] = collections.defaultdict(list)
        for state_id, found in enumerate(automaton.states):
            self.assertFalse(found.charset.is_empty())
            if found.instruction is None:
                self.assertEqual(automaton.retry, state_id)
                self.assertEqual(found.charset, ANY)
            else:
                instruction = program.instructions[found.instruction]
                self.assertEqual(instruction[0], CHAR)
                self.assertTrue(is_subset(found.charset, instruction[1]))
            copies[(found.instruction, found.charset)].append(found.copy)
            targets = [t.target for t in automaton.transitions[state_id]]
            # Arrivals with one key from one source go to different copies.
            self.assertEqual(len(set(targets)), len(targets))
            for transition in automaton.transitions[state_id]:
                self.assertTrue(0 <= transition.target < count)
                self.assertFalse(transition.label.is_empty())
                self.assertTrue(is_subset(transition.label, found.charset))
            for accept in automaton.accepts[state_id]:
                self.assertFalse(accept.label.is_empty())
                self.assertTrue(is_subset(accept.label, found.charset))
                self.assertTrue(accept.at_end or not accept.next_chars.is_empty())
        for accept in automaton.initial_accepts:
            self.assertIsNone(accept.label)
            self.assertTrue(accept.at_end or not accept.next_chars.is_empty())
        # A key with k copies has copies 1..k, all with the same outgoing edges.
        id_of = {key: state_id for state_id, key in enumerate(keys)}
        for (instruction, charset), numbers in copies.items():
            self.assertEqual(sorted(numbers), list(range(1, len(numbers) + 1)))
            if instruction is None:
                continue
            edge_lists = {
                tuple(automaton.transitions[id_of[(instruction, charset, n)]])
                for n in numbers
            }
            self.assertEqual(len(edge_lists), 1, "copies of one key differ in edges")
        self.assertEqual(len(set(automaton.initial)), len(automaton.initial))
        if automaton.retry is not None:
            self.assertEqual(automaton.initial[-1], automaton.retry)
        # Ids are the breadth-first discovery order from initial.
        order: List[int] = []
        discovered = set()
        for state_id in automaton.initial:
            if state_id not in discovered:
                discovered.add(state_id)
                order.append(state_id)
        position = 0
        while position < len(order):
            for transition in automaton.transitions[order[position]]:
                if transition.target not in discovered:
                    discovered.add(transition.target)
                    order.append(transition.target)
            position += 1
        self.assertEqual(order, list(range(count)))

    def assert_automaton(
        self,
        pattern: str,
        initial: List[Key],
        edges: Dict[Key, list],
        accepts: Optional[Dict[Key, set]] = None,
        initial_accepts: Optional[set] = None,
        mode: str = "match",
        flags: str = "",
        ordered: bool = True,
    ) -> None:
        """``edges`` lists every state; ``accepts`` omits states that have none.
        ``ordered=False`` compares each state's edges as a multiset, for edges whose
        relative order the spec does not fix."""
        automaton, program = self.build(pattern, mode, flags)
        actual = canonical(automaton, program)
        self.assertEqual(actual["initial"], initial)
        self.assertEqual(set(actual["edges"]), set(edges), "the set of states")
        for key, expected in edges.items():
            if ordered:
                self.assertEqual(actual["edges"][key], expected, "edges of %r" % (key,))
            else:
                self.assertEqual(
                    collections.Counter(actual["edges"][key]),
                    collections.Counter(expected),
                    "edges of %r" % (key,),
                )
        if accepts is not None:
            for key in edges:
                self.assertEqual(
                    actual["accepts"][key], accepts.get(key, set()), "accepts of %r" % (key,)
                )
        if initial_accepts is not None:
            self.assertEqual(actual["initial_accepts"], initial_accepts)
        self.assertEqual(actual["retry"], RETRY if mode == "search" else None)


class HandCheckedAutomatonTests(AutomatonTestCase):
    def test_single_character(self):
        # 0 CHAR a; 1 MATCH. Start -> CHAR a. After a -> MATCH.
        a = state(0, SET_A)
        self.assert_automaton(
            "a",
            initial=[a],
            edges={a: []},
            accepts={a: {(SET_A, ANY, True)}},
            initial_accepts=set(),
        )

    def test_concatenation_chains_states(self):
        # 0 CHAR a; 1 CHAR b; 2 MATCH.
        a, b = state(0, SET_A), state(1, SET_B)
        self.assert_automaton(
            "ab",
            initial=[a],
            edges={a: [(b, SET_A)], b: []},
            accepts={b: {(SET_B, ANY, True)}},
            initial_accepts=set(),
        )

    def test_alternation_gives_two_initial_states_in_priority_order(self):
        # CPython keeps a|bc as BRANCH [a], [b, c].
        # 0 SPLIT 1,3; 1 CHAR a; 2 JMP 5; 3 CHAR b; 4 CHAR c; 5 MATCH.
        a, b, c = state(0, SET_A), state(1, SET_B), state(2, SET_C)
        self.assert_automaton(
            "a|bc",
            initial=[a, b],
            edges={a: [], b: [(c, SET_B)], c: []},
            accepts={a: {(SET_A, ANY, True)}, c: {(SET_C, ANY, True)}},
            initial_accepts=set(),
        )

    def test_alternation_of_two_letters_is_one_character_set(self):
        # CPython parses a|b as IN [LITERAL a, LITERAL b]: 0 CHAR [ab]; 1 MATCH.
        set_ab = CharSet.range(ord("a"), ord("b"))
        ab = state(0, set_ab)
        self.assert_automaton(
            "a|b",
            initial=[ab],
            edges={ab: []},
            accepts={ab: {(set_ab, ANY, True)}},
            initial_accepts=set(),
        )

    def test_star_loops_on_itself_and_accepts_the_empty_prefix(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,0,None,greedy,2,5; 2 LOOP_ITER 0; 3 CHAR a;
        # 4 JMP 1; 5 MATCH.
        # Start: CHECK (fresh, min 0) B: ITER (optional, started {0}) -> CHAR a;
        # E: MATCH. After a: CHECK (count >= 1) B: ITER (started empty) -> CHAR a;
        # E: MATCH.
        a = state(0, SET_A)
        self.assert_automaton(
            "a*",
            initial=[a],
            edges={a: [(a, SET_A)]},
            accepts={a: {(SET_A, ANY, True)}},
            initial_accepts={(None, ANY, True)},
        )

    def test_plus_needs_no_copies(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,1,None,greedy,2,5; 2 LOOP_ITER 0; 3 CHAR a;
        # 4 JMP 1; 5 MATCH.
        # Start: fresh and min 1, so body only, mandatory ITER -> CHAR a (#1).
        # After a: B -> CHAR a (#1); E -> MATCH. One arrival per source: one copy.
        a = state(0, SET_A)
        self.assert_automaton(
            "a+",
            initial=[a],
            edges={a: [(a, SET_A)]},
            accepts={a: {(SET_A, ANY, True)}},
            initial_accepts=set(),
        )

    def test_nested_plus_has_two_copies_of_its_state(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,1,None,greedy,2,11; 2 LOOP_ITER 0; 3 SAVE 0;
        # 4 LOOP_INIT 1; 5 LOOP_CHECK 1,1,None,greedy,6,9; 6 LOOP_ITER 1; 7 CHAR a;
        # 8 JMP 5; 9 SAVE 1; 10 JMP 1; 11 MATCH.
        # Start: both loops fresh with min 1 -> body only -> CHAR a (#1).
        # After a: CHECK 1 B: ITER 1 (optional) -> CHAR a (#1).
        #   CHECK 1 E: CHECK 0 B: ITER 0 (optional), LOOP_INIT 1 (fresh, so body
        #   only, mandatory ITER 1) -> CHAR a (#2); CHECK 0 E: MATCH.
        a1, a2 = state(0, SET_A, 1), state(0, SET_A, 2)
        self.assert_automaton(
            "(a+)+",
            initial=[a1],
            edges={a1: [(a1, SET_A), (a2, SET_A)], a2: [(a1, SET_A), (a2, SET_A)]},
            accepts={a1: {(SET_A, ANY, True)}, a2: {(SET_A, ANY, True)}},
            initial_accepts=set(),
        )

    def test_alternation_of_one_letter_under_star_uses_two_instructions_not_copies(self):
        # (a|ONLY_A)*, both options matching only a:
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,0,None,greedy,2,10; 2 LOOP_ITER 0; 3 SAVE 0;
        # 4 SPLIT 5,7; 5 CHAR a; 6 JMP 8; 7 CHAR [a]; 8 SAVE 1; 9 JMP 1; 10 MATCH.
        # Every source: B -> CHAR a (address 5), CHAR [a] (address 7); E -> MATCH.
        # The two arrivals have different keys, so each key has one copy.
        p, q = state(0, SET_A), state(1, SET_A)
        self.assert_automaton(
            "(a|" + ONLY_A + ")*",
            initial=[p, q],
            edges={p: [(p, SET_A), (q, SET_A)], q: [(p, SET_A), (q, SET_A)]},
            accepts={p: {(SET_A, ANY, True)}, q: {(SET_A, ANY, True)}},
            initial_accepts={(None, ANY, True)},
        )

    def test_star_of_star_has_two_copies_of_its_state(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,0,None,greedy,2,11; 2 LOOP_ITER 0; 3 SAVE 0;
        # 4 LOOP_INIT 1; 5 LOOP_CHECK 1,0,None,greedy,6,9; 6 LOOP_ITER 1; 7 CHAR a;
        # 8 JMP 5; 9 SAVE 1; 10 JMP 1; 11 MATCH.
        # Start: CHECK 0 B: ITER 0 (started {0}), CHECK 1 B: ITER 1 -> CHAR a (#1);
        #   CHECK 1 E: CHECK 0 B: ITER 0 dead (0 started); E: MATCH. CHECK 0 E: MATCH.
        # After a: CHECK 1 B: ITER 1 -> CHAR a (#1). CHECK 1 E: CHECK 0 B: ITER 0
        #   (started {0}), LOOP_INIT 1, ITER 1 -> CHAR a (#2); [its exit: ITER 0
        #   dead, MATCH]. CHECK 0 E: MATCH.
        a1, a2 = state(0, SET_A, 1), state(0, SET_A, 2)
        self.assert_automaton(
            "(a*)*",
            initial=[a1],
            edges={a1: [(a1, SET_A), (a2, SET_A)], a2: [(a1, SET_A), (a2, SET_A)]},
            accepts={a1: {(SET_A, ANY, True)}, a2: {(SET_A, ANY, True)}},
            initial_accepts={(None, ANY, True)},
        )

    def test_bounded_counted_repeat_is_written_out_as_copies_of_its_body(self):
        # Analysis form of a{2,3} (section 4.3): 0 LOOP_INIT 0; 1 ITER_MANDATORY 0;
        # 2 CHAR a; 3 ITER_MANDATORY 0; 4 CHAR a; 5 SPLIT 6,8; 6 ITER_OPTIONAL 0;
        # 7 CHAR a; 8 MATCH. Three CHARs, each reached by one path.
        c1, c2, c3 = state(0, SET_A), state(1, SET_A), state(2, SET_A)
        self.assert_automaton(
            "a{2,3}",
            initial=[c1],
            edges={c1: [(c2, SET_A)], c2: [(c3, SET_A)], c3: []},
            accepts={c2: {(SET_A, ANY, True)}, c3: {(SET_A, ANY, True)}},
            initial_accepts=set(),
        )

    def test_unbounded_counted_repeat_ends_in_one_loop(self):
        # Analysis form of a{2,}: 0 LOOP_INIT 0; 1 ITER_MANDATORY 0; 2 CHAR a;
        # 3 ITER_MANDATORY 0; 4 CHAR a; 5 SPLIT 6,9; 6 ITER_OPTIONAL 0; 7 CHAR a;
        # 8 JMP 5; 9 MATCH. From the third CHAR, ITER_OPTIONAL starts afresh (nothing
        # started on that walk), so it loops on itself.
        c1, c2, c3 = state(0, SET_A), state(1, SET_A), state(2, SET_A)
        self.assert_automaton(
            "a{2,}",
            initial=[c1],
            edges={c1: [(c2, SET_A)], c2: [(c3, SET_A)], c3: [(c3, SET_A)]},
            accepts={c2: {(SET_A, ANY, True)}, c3: {(SET_A, ANY, True)}},
            initial_accepts=set(),
        )

    def test_repeat_with_maximum_zero_never_enters_its_body(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,0,0,greedy,2,5; 2 LOOP_ITER 0; 3 CHAR a;
        # 4 JMP 1; 5 CHAR b; 6 MATCH. Maximum 0: exit only, so CHAR a is no state.
        b = state(1, SET_B)
        self.assert_automaton("a{0}b", initial=[b], edges={b: []})

    def test_lazy_loop_puts_the_exit_before_the_body(self):
        # (?:a|ONLY_B)*?c:
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,0,None,lazy,2,8; 2 LOOP_ITER 0; 3 SPLIT 4,6;
        # 4 CHAR a; 5 JMP 7; 6 CHAR [b]; 7 JMP 1; 8 CHAR c; 9 MATCH.
        # Every source: E first -> CHAR c; then B -> CHAR a, CHAR [b].
        a, b, c = state(0, SET_A), state(1, SET_B), state(2, SET_C)
        self.assert_automaton(
            "(?:a|" + ONLY_B + ")*?c",
            initial=[c, a, b],
            edges={
                a: [(c, SET_A), (a, SET_A), (b, SET_A)],
                b: [(c, SET_B), (a, SET_B), (b, SET_B)],
                c: [],
            },
            accepts={c: {(SET_C, ANY, True)}},
        )


class EmptyIterationTests(AutomatonTestCase):
    def test_empty_loop_inside_empty_loop_has_no_states(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0 (body 2, exit 12); 2 LOOP_ITER 0; 3 SAVE 0;
        # 4 LOOP_INIT 1; 5 LOOP_CHECK 1 (body 6, exit 10); 6 LOOP_ITER 1; 7 SAVE 2;
        # 8 SAVE 3; 9 JMP 5; 10 SAVE 1; 11 JMP 1; 12 MATCH.
        # No CHAR, and every second empty iteration is dead, so the walk ends with
        # MATCH only.
        self.assert_automaton(
            "(()*)*", initial=[], edges={}, initial_accepts={(None, ANY, True)}
        )

    def test_empty_loop_inside_empty_loop_reaches_what_follows_by_three_paths(self):
        # The walk of (()*)* above, with CHAR b in place of MATCH:
        # B(0) B(1) [ITER 1 again dead] E(1) [ITER 0 again dead] E(0) -> b (#1);
        # B(0) E(1) [ITER 0 again dead] E(0) -> b (#2); E(0) -> b (#3).
        b1, b2, b3 = state(0, SET_B, 1), state(0, SET_B, 2), state(0, SET_B, 3)
        self.assert_automaton(
            "(()*)*b",
            initial=[b1, b2, b3],
            edges={b1: [], b2: [], b3: []},
            accepts={k: {(SET_B, ANY, True)} for k in (b1, b2, b3)},
        )

    def test_empty_body_loop_in_loop_reaches_what_follows_by_three_paths(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0 (body 2, exit 10); 2 LOOP_ITER 0; 3 SAVE 0;
        # 4 LOOP_INIT 1; 5 LOOP_CHECK 1 (body 6, exit 8); 6 LOOP_ITER 1; 7 JMP 5;
        # 8 SAVE 1; 9 JMP 1; 10 CHAR b; 11 MATCH. Same three paths as (()*)*b.
        # The matcher's CHAR b succeeds three times at position 0 of "b" (hand trace).
        b1, b2, b3 = state(0, SET_B, 1), state(0, SET_B, 2), state(0, SET_B, 3)
        self.assert_automaton(
            "((?:)*)*b", initial=[b1, b2, b3], edges={b1: [], b2: [], b3: []}
        )

    def test_optional_empty_alternative_under_star_gives_three_initial_entries(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0 (body 2, exit 7); 2 LOOP_ITER 0; 3 SPLIT 4,5;
        # 4 JMP 6; 5 CHAR a; 6 JMP 1; 7 CHAR b; 8 MATCH.
        # Every source: B, empty option, back to CHECK 0: B dead, E -> b (#1);
        # B, option a -> a; E -> b (#2).
        a = state(0, SET_A)
        b1, b2 = state(1, SET_B, 1), state(1, SET_B, 2)
        self.assert_automaton(
            "(?:|a)*b",
            initial=[b1, a, b2],
            edges={a: [(b1, SET_A), (a, SET_A), (b2, SET_A)], b1: [], b2: []},
        )

    def test_star_of_star_before_a_letter(self):
        # (a*)* as above with CHAR b (index 1) in place of MATCH.
        # Start: B B -> a (#1); B E [ITER 0 dead] E -> b (#1); E -> b (#2).
        # After a: B -> a (#1); E B (new inner loop) B -> a (#2); E B E [ITER 0 dead]
        #   E -> b (#1); E E -> b (#2).
        a1, a2 = state(0, SET_A, 1), state(0, SET_A, 2)
        b1, b2 = state(1, SET_B, 1), state(1, SET_B, 2)
        after_a = [(a1, SET_A), (a2, SET_A), (b1, SET_A), (b2, SET_A)]
        self.assert_automaton(
            "(a*)*b",
            initial=[a1, b1, b2],
            edges={a1: after_a, a2: after_a, b1: [], b2: []},
        )

    def test_three_nested_stars_give_four_copies(self):
        # Loops 0 > 1 > 2 around CHAR a. After a (nothing fresh, nothing started):
        #   #1 continue loop 2;
        #   #2 leave 2, new iteration of 1, fresh 2 iterates;
        #   #3 leave 2, new iteration of 1 whose fresh 2 leaves at once, loop 1 again
        #      dead so leave 1, new iteration of 0, fresh 1 and fresh 2 iterate;
        #   #4 leave 2, leave 1 directly, new iteration of 0, fresh 1 and 2 iterate.
        # From the start every loop is fresh and only one path reaches CHAR a.
        copies = [state(0, SET_A, n) for n in (1, 2, 3, 4)]
        after_a = [(k, SET_A) for k in copies]
        self.assert_automaton(
            "((a*)*)*", initial=[copies[0]], edges={k: after_a for k in copies}
        )

    def test_mandatory_iteration_does_not_use_up_the_empty_iteration(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0,1,None,greedy (body 2, exit 11); 2 LOOP_ITER 0;
        # 3 SAVE 0; 4 LOOP_INIT 1; 5 LOOP_CHECK 1,0,None,greedy (body 6, exit 9);
        # 6 LOOP_ITER 1; 7 CHAR a; 8 JMP 5; 9 SAVE 1; 10 JMP 1; 11 CHAR b; 12 MATCH.
        # Start: loop 0 is fresh with minimum 1, so body only, and its ITER is
        # mandatory: not added to started. B(1) -> a (#1). E(1): loop 0 not fresh,
        # B(0) is an optional ITER, allowed, fresh loop 1 B -> a (#2), E(1) [ITER 0
        # again dead] E(0) -> b (#1). E(0) -> b (#2).
        # After a: B(1) -> a (#1); E(1) B(0) B(1) -> a (#2); E(1) B(0) E(1) [dead]
        # E(0) -> b (#1); E(1) E(0) -> b (#2).
        # Had the mandatory iteration counted as the empty one, the start would reach
        # a and b once each (docs/04-theory.md section 3.1).
        a1, a2 = state(0, SET_A, 1), state(0, SET_A, 2)
        b1, b2 = state(1, SET_B, 1), state(1, SET_B, 2)
        after_a = [(a1, SET_A), (a2, SET_A), (b1, SET_A), (b2, SET_A)]
        self.assert_automaton(
            "(a*)+b",
            initial=[a1, a2, b1, b2],
            edges={a1: after_a, a2: after_a, b1: [], b2: []},
        )

    def test_written_out_mandatory_copy_does_not_use_up_the_empty_iteration(self):
        # Analysis form of (a*){1,2}b (copies 2): 0 LOOP_INIT 0; 1 ITER_MANDATORY 0;
        # 2 SAVE 0; 3 LOOP_INIT 1; 4 LOOP_CHECK 1 (body 5, exit 8); 5 LOOP_ITER 1;
        # 6 CHAR a (p); 7 JMP 4; 8 SAVE 1; 9 SPLIT 10,18; 10 ITER_OPTIONAL 0; 11 SAVE 0;
        # 12 LOOP_INIT 1; 13 LOOP_CHECK 1 (body 14, exit 17); 14 LOOP_ITER 1;
        # 15 CHAR a (q); 16 JMP 13; 17 SAVE 1; 18 CHAR b; 19 MATCH.
        # Start: mandatory copy, B(1) -> p; E(1), SPLIT first: ITER_OPTIONAL (nothing
        # started), B(1) -> q, E(1) -> b (#1); SPLIT second -> b (#2).
        # After p: B(1) -> p; E(1) then the same as from the start: q, b (#1), b (#2).
        # After q: B(1) -> q; E(1) -> b (#1).
        p, q = state(0, SET_A), state(1, SET_A)
        b1, b2 = state(2, SET_B, 1), state(2, SET_B, 2)
        self.assert_automaton(
            "(a*){1,2}b",
            initial=[p, q, b1, b2],
            edges={
                p: [(p, SET_A), (q, SET_A), (b1, SET_A), (b2, SET_A)],
                q: [(q, SET_A), (b1, SET_A)],
                b1: [],
                b2: [],
            },
        )

    def test_optional_inside_star_needs_no_copies(self):
        # After a, a? is at its maximum (count 1, not fresh): exit only. Then loop 0
        # iterates once, a fresh a? reaches a (#1) or exits, and loop 0's second
        # empty iteration is dead. One arrival.
        a = state(0, SET_A)
        self.assert_automaton("(a?)*", initial=[a], edges={a: [(a, SET_A)]})

    def test_empty_alternative_first_inside_star_needs_no_copies(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0 (body 2, exit 9); 2 LOOP_ITER 0; 3 SAVE 0;
        # 4 SPLIT 5,6; 5 JMP 7; 6 CHAR a; 7 SAVE 1; 8 JMP 1; 9 MATCH.
        # Empty option: back to CHECK 0, ITER 0 dead, MATCH. Option a: one arrival.
        a = state(0, SET_A)
        self.assert_automaton(
            "(|a)*",
            initial=[a],
            edges={a: [(a, SET_A)]},
            accepts={a: {(SET_A, ANY, True)}},
            initial_accepts={(None, ANY, True)},
        )

    def test_star_of_letter_or_empty_inside_star_gives_three_copies(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0 (body 2, exit 11); 2 LOOP_ITER 0;
        # 3 LOOP_INIT 1; 4 LOOP_CHECK 1 (body 5, exit 10); 5 LOOP_ITER 1;
        # 6 SPLIT 7,9; 7 CHAR a; 8 JMP 9; 9 JMP 4; 10 JMP 1; 11 MATCH.
        # After a: #1 loop 1 iterates, option a; #2 loop 1 iterates, empty option,
        # loop 1 again dead, leave, loop 0 iterates, fresh loop 1 iterates, option a;
        # #3 leave loop 1, loop 0 iterates, fresh loop 1 iterates, option a.
        copies = [state(0, SET_A, n) for n in (1, 2, 3)]
        after_a = [(k, SET_A) for k in copies]
        self.assert_automaton(
            "(?:(?:a|)*)*", initial=[copies[0]], edges={k: after_a for k in copies}
        )

    def test_walk_terminates_on_nested_empty_loops(self):
        # Termination and the invariants are the claim here; exact shapes are above.
        for pattern in (
            "((()*)*)*",
            "(?:(?:(?:)*)*)*",
            "((a?)*)*",
            "(?:a*|b*)*",
            "((a|)*)*",
            "(?:(?:|a)*|(?:b|)*)*c",
            "(?:()*)+",
            "(?:(?:)*?)*",
        ):
            for mode in ("match", "search"):
                with self.subTest(pattern=pattern, mode=mode):
                    self.build(pattern, mode)


class AssertionTests(AutomatonTestCase):
    def test_string_start_holds_only_at_the_program_start(self):
        # 0 LOOP_INIT 0; 1 LOOP_CHECK 0 (body 2, exit 6); 2 LOOP_ITER 0; 3 ASSERT BOS;
        # 4 CHAR a; 5 JMP 1; 6 MATCH.
        # From the start, prev allows the start of the string. After a, prev must be
        # the start only, so the label {a} & EMPTY is empty and there is no edge.
        a = state(0, SET_A)
        self.assert_automaton(
            "(?:^a)*",
            initial=[a],
            edges={a: []},
            accepts={a: {(SET_A, ANY, True)}},
            initial_accepts={(None, ANY, True)},
        )

    def test_string_start_is_not_reachable_from_retry(self):
        # RETRY's character is a previous character, never the start of the string.
        a = state(0, SET_A)
        self.assert_automaton(
            "^a", mode="search", initial=[a, RETRY], edges={a: [], RETRY: [(RETRY, ANY)]}
        )

    def test_dollar_accepts_before_a_newline_or_at_the_end(self):
        a = state(0, SET_A)
        self.assert_automaton(
            "a$", initial=[a], edges={a: []}, accepts={a: {(SET_A, NEWLINE, True)}}
        )

    def test_dollar_lets_a_newline_follow(self):
        # 0 CHAR a; 1 ASSERT DOLLAR; 2 CHAR \n; 3 CHAR b; 4 MATCH.
        # After a: next narrowed to {\n}, so CHAR \n keeps {\n}.
        a, newline, b = state(0, SET_A), state(1, NEWLINE), state(2, SET_B)
        self.assert_automaton(
            "a$\nb",
            initial=[a],
            edges={a: [(newline, SET_A)], newline: [(b, NEWLINE)], b: []},
        )

    def test_dollar_stops_any_other_character(self):
        # {b} & {\n} is empty, so the arrival is dead and CHAR b is no state.
        a = state(0, SET_A)
        self.assert_automaton("a$b", initial=[a], edges={a: []})

    def test_end_of_string_accepts_only_at_the_end(self):
        a = state(0, SET_A)
        self.assert_automaton(
            "a\\Z", initial=[a], edges={a: []}, accepts={a: {(SET_A, CharSet.EMPTY, True)}}
        )

    def test_word_boundary_at_the_start_needs_a_word_character_next(self):
        # Branch 1 needs a previous word character: not the start. Branch 2: next in
        # W, so the effective set of '.' is DOT & W.
        program = analysis_program("\\b.")
        word = program.word
        dot = state(0, DOT.intersect(word))
        self.assert_automaton("\\b.", initial=[dot], edges={dot: []})

    def test_word_boundary_after_retry_splits_into_two_effective_sets(self):
        # Branch 1: label ANY & W, effective DOT & not-W. Branch 2: label not-W,
        # effective DOT & W, the same key as the initial state.
        word = analysis_program("\\b.").word
        after_word = state(0, DOT.intersect(word.negate()))
        after_other = state(0, DOT.intersect(word))
        self.assert_automaton(
            "\\b.",
            mode="search",
            initial=[after_other, RETRY],
            edges={
                after_word: [],
                after_other: [],
                RETRY: [(after_word, word), (after_other, word.negate()), (RETRY, ANY)],
            },
            # The order of a boundary's two branches is not fixed by the spec.
            ordered=False,
        )

    def test_word_boundary_before_a_letter_after_retry(self):
        # Branch 1 would need a non-word a: dead. Branch 2: label not-W.
        word = analysis_program("\\ba").word
        a = state(0, SET_A)
        self.assert_automaton(
            "\\ba",
            mode="search",
            initial=[a, RETRY],
            edges={a: [], RETRY: [(a, word.negate()), (RETRY, ANY)]},
        )

    def test_not_word_boundary_before_a_letter_cannot_hold_at_the_start(self):
        # Branch 1 needs a previous word character; branch 2 needs a non-word next.
        self.assert_automaton("\\Ba", initial=[], edges={})

    def test_not_word_boundary_before_a_letter_after_retry(self):
        word = analysis_program("\\Ba").word
        a = state(0, SET_A)
        self.assert_automaton(
            "\\Ba",
            mode="search",
            initial=[RETRY],
            edges={a: [], RETRY: [(a, word), (RETRY, ANY)]},
        )

    def test_word_boundary_between_two_letters_gives_no_transition(self):
        # Branch 1: next must be not-W, {b} & not-W is empty. Branch 2: label
        # {a} & not-W is empty. CHAR b is no state.
        a = state(0, SET_A)
        self.assert_automaton("a\\bb", initial=[a], edges={a: []})

    def test_word_boundary_between_a_letter_and_a_space(self):
        a, space = state(0, SET_A), state(1, SPACE)
        self.assert_automaton(
            "a\\b ", initial=[a], edges={a: [(space, SET_A)], space: []}
        )

    def test_word_boundary_accept_needs_a_non_word_character_or_the_end(self):
        word = analysis_program("a\\b").word
        a = state(0, SET_A)
        self.assert_automaton(
            "a\\b",
            initial=[a],
            edges={a: []},
            accepts={a: {(SET_A, word.negate(), True)}},
        )

    def test_word_boundary_alone_accepts_at_the_start_before_a_word_character(self):
        word = analysis_program("\\b").word
        self.assert_automaton(
            "\\b", initial=[], edges={}, initial_accepts={(None, word, False)}
        )

    def test_not_word_boundary_alone_accepts_at_the_start_before_a_non_word(self):
        word = analysis_program("\\B").word
        self.assert_automaton(
            "\\B", initial=[], edges={}, initial_accepts={(None, word.negate(), True)}
        )

    def test_multiline_line_start_holds_after_a_newline(self):
        # 0 CHAR \n; 1 ASSERT LINE_START; 2 CHAR a; 3 MATCH.
        newline, a = state(0, NEWLINE), state(1, SET_A)
        self.assert_automaton(
            "\n^a", flags="m", initial=[newline], edges={newline: [(a, NEWLINE)], a: []}
        )

    def test_multiline_line_start_fails_after_another_character(self):
        x = state(0, SET_X)
        self.assert_automaton("x^a", flags="m", initial=[x], edges={x: []})

    def test_multiline_line_start_after_retry_needs_a_newline(self):
        a = state(0, SET_A)
        self.assert_automaton(
            "^a",
            flags="m",
            mode="search",
            initial=[a, RETRY],
            edges={a: [], RETRY: [(a, NEWLINE), (RETRY, ANY)]},
        )


class AcceptTests(AutomatonTestCase):
    def test_no_accept_before_the_last_character(self):
        automaton, _ = self.build("ab")
        self.assertEqual(len(automaton.initial_accepts), 0)
        self.assertEqual(len(automaton.accepts[automaton.initial[0]]), 0)

    def test_match_and_fullmatch_give_the_same_automaton(self):
        for pattern in ("a", "a*", "(a+)+", "(?:|a)*b", "a$\nb", "\\ba\\b", "a{2,3}"):
            with self.subTest(pattern=pattern):
                program = analysis_program(pattern)
                matched = build_automaton(program, "match")
                full = build_automaton(program, "fullmatch")
                self.assertEqual(full.states, matched.states)
                self.assertEqual(full.transitions, matched.transitions)
                self.assertEqual(full.initial, matched.initial)
                self.assertIsNone(full.retry)


class SearchModeTests(AutomatonTestCase):
    def test_retry_state_shape(self):
        automaton, _ = self.build("ab", "search")
        retry = automaton.retry
        self.assertIsNotNone(retry)
        found = automaton.states[retry]
        self.assertIsNone(found.instruction)
        self.assertEqual(found.charset, CharSet.range(0, 0x10FFFF))
        self.assertEqual(found.copy, 1)
        self.assertEqual(automaton.initial[-1], retry)
        last = automaton.transitions[retry][-1]
        self.assertEqual((last.target, last.label), (retry, CharSet.range(0, 0x10FFFF)))

    def test_match_modes_have_no_retry(self):
        for mode in ("match", "fullmatch"):
            with self.subTest(mode=mode):
                automaton, _ = self.build("a*b", mode)
                self.assertIsNone(automaton.retry)
                for found in automaton.states:
                    self.assertIsNotNone(found.instruction)

    def test_search_for_one_letter(self):
        a = state(0, SET_A)
        self.assert_automaton(
            "a",
            mode="search",
            initial=[a, RETRY],
            edges={a: [], RETRY: [(a, ANY), (RETRY, ANY)]},
            accepts={a: {(SET_A, ANY, True)}},
        )

    def test_retry_can_accept_the_empty_match_at_the_next_position(self):
        # After RETRY consumes any character, the walk from the program start of a*
        # reaches CHAR a and MATCH, with nothing narrowing prev or next.
        a = state(0, SET_A)
        self.assert_automaton(
            "a*",
            mode="search",
            initial=[a, RETRY],
            edges={a: [(a, SET_A)], RETRY: [(a, ANY), (RETRY, ANY)]},
            accepts={a: {(SET_A, ANY, True)}, RETRY: {(ANY, ANY, True)}},
            initial_accepts={(None, ANY, True)},
        )

    def test_retry_enters_the_first_copy(self):
        # From the program start (a+)+ has one path to CHAR a, so RETRY's edge goes
        # to copy 1.
        a1, a2 = state(0, SET_A, 1), state(0, SET_A, 2)
        self.assert_automaton(
            "(a+)+",
            mode="search",
            initial=[a1, RETRY],
            edges={
                a1: [(a1, SET_A), (a2, SET_A)],
                a2: [(a1, SET_A), (a2, SET_A)],
                RETRY: [(a1, ANY), (RETRY, ANY)],
            },
        )


def empty_alternation(options: int) -> str:
    return "(?:" + "|" * (options - 1) + ")"


class LimitTests(AutomatonTestCase):
    def assert_budget_error(self, error, limit_constant: str, maximum: int) -> None:
        self.assertIsInstance(error, SisyphusError)
        self.assertEqual(error.limit, limits.LIMIT_NAMES[limit_constant])
        self.assertEqual(error.maximum, maximum)
        self.assertGreater(error.value, maximum)

    def test_epsilon_paths_at_the_limit_build(self):
        # Every path through a sequence of empty alternations reaches CHAR a: the
        # counts multiply. 2**4 * 5**3 = 2000 = MAX_EPSILON_PATHS, all from the
        # program start, so there are 2000 copies of CHAR a and 2000 initial entries.
        self.assertEqual(limits.MAX_EPSILON_PATHS, 2000)
        pattern = empty_alternation(2) * 4 + empty_alternation(5) * 3 + "a"
        automaton, program = self.build(pattern)
        self.assertEqual(len(automaton.initial), 2000)
        self.assertEqual(
            canonical(automaton, program)["initial"],
            [state(0, SET_A, n) for n in range(1, 2001)],
        )

    def test_epsilon_paths_over_the_limit_raise(self):
        # 3 * 23 * 29 = 2001 paths from the program start to CHAR a.
        pattern = empty_alternation(3) + empty_alternation(23) + empty_alternation(29) + "a"
        program = analysis_program(pattern)
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(program, "match")
        self.assert_budget_error(caught.exception, "MAX_EPSILON_PATHS", 2000)

    def test_eleven_empty_alternations_raise(self):
        # 2**11 = 2048 paths to CHAR a.
        program = analysis_program(empty_alternation(2) * 11 + "a")
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(program, "match")
        # 2048 copies would be within MAX_AUTOMATON_STATES, so only the path limit
        # can be the reason.
        self.assert_budget_error(caught.exception, "MAX_EPSILON_PATHS", 2000)

    def test_states_at_the_limit_build(self):
        # Each literal is its own CHAR instruction, so 'a' * n has n states.
        self.assertEqual(limits.MAX_AUTOMATON_STATES, 4000)
        automaton, _ = self.build("a" * 4000)
        self.assertEqual(len(automaton.states), 4000)

    def test_states_over_the_limit_raise(self):
        program = analysis_program("a" * 4001)
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(program, "match")
        self.assert_budget_error(caught.exception, "MAX_AUTOMATON_STATES", 4000)

    def test_retry_counts_toward_the_state_limit(self):
        # 3999 CHAR states plus RETRY is 4000; 4000 plus RETRY is 4001.
        automaton, _ = self.build("a" * 3999, "search")
        self.assertEqual(len(automaton.states), 4000)
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(analysis_program("a" * 4000), "search")
        self.assert_budget_error(caught.exception, "MAX_AUTOMATON_STATES", 4000)

    def test_regression_state_limit_cannot_be_jumped_by_retry(self):
        # Found by the M4 verdict tests: the check was len(states) == limit, and RETRY
        # was appended without it. With a limit of 1, "abc" in search mode has its one
        # initial state, then RETRY makes 2, and the equality never held again: T grew
        # to 4 states. RETRY must count like any other state.
        program = analysis_program("abc")
        with mock.patch.object(limits, "MAX_AUTOMATON_STATES", 1):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                build_automaton(program, "search")
        self.assert_budget_error(caught.exception, "MAX_AUTOMATON_STATES", 1)

    def assert_walk_steps(self, pattern: str, steps: int) -> None:
        """Building ``pattern`` dispatches exactly ``steps`` walk instructions: it
        builds with that budget and fails with one less."""
        program = analysis_program(pattern)
        with mock.patch.object(limits, "MAX_EPSILON_STEPS", steps):
            build_automaton(program, "match")
        with mock.patch.object(limits, "MAX_EPSILON_STEPS", steps - 1):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                build_automaton(program, "match")
        self.assert_budget_error(caught.exception, "MAX_EPSILON_STEPS", steps - 1)
        self.assertEqual(caught.exception.value, steps)

    def test_epsilon_steps_count_every_dispatched_instruction(self):
        # "ab": the walk from the start dispatches CHAR a; the one after a dispatches
        # CHAR b; the one after b dispatches MATCH. Three walks of one step.
        self.assert_walk_steps("ab", 3)

    def test_alternatives_that_rejoin_share_one_walk(self):
        # (?:a|ONLY_A|ONLY_A)b compiles to
        #   0 SPLIT 1,3   1 CHAR a   2 JMP 7   3 SPLIT 4,6   4 CHAR [a]   5 JMP 7
        #   6 CHAR [a]   7 CHAR b   8 MATCH
        # From the start: SPLIT 0, CHAR 1; SPLIT 3, CHAR 4; CHAR 6: five steps. The
        # three a states continue at 2, 5 and 7, which all lead to 7 through jumps
        # only, so they share one walk: CHAR 7, one step. After b: MATCH, one step.
        # Seven in all; walking each a state's jump separately would make twelve.
        self.assert_walk_steps("(?:a|" + ONLY_A + "|" + ONLY_A + ")b", 7)

    def test_changing_the_loops_a_path_carries_costs_one_step_per_loop(self):
        # a{0}a{0}b:  0 LOOP_INIT 0   1 LOOP_CHECK 0 (max 0, leave 5)   2-4 body
        #             5 LOOP_INIT 1   6 LOOP_CHECK 1 (max 0, leave 10)  7-9 body
        #             10 CHAR b   11 MATCH
        # From the start: LOOP_INIT 0 (1, then carries loop 0: 1 more), LOOP_CHECK (1),
        # LOOP_INIT 1 (1, then carries loops 0 and 1: 2 more), LOOP_CHECK (1), CHAR b
        # (1): 8. After b: MATCH (1). 9 in all.
        self.assert_walk_steps("a{0}a{0}b", 9)

    def test_loop_iterations_charge_the_loops_carried(self):
        # (?:a{0})*b:  0 LOOP_INIT 0   1 LOOP_CHECK 0 (min 0, unbounded, body 2,
        #   leave 9)   2 LOOP_ITER 0   3 LOOP_INIT 1   4 LOOP_CHECK 1 (max 0, leave 8)
        #   5 LOOP_ITER 1   6 CHAR a   7 JMP 4   8 JMP 1   9 CHAR b   10 MATCH
        # From the start, step by step: LOOP_INIT 0, 1 + 1 (fresh {0}): 2. LOOP_CHECK 0,
        # count 0, takes the body and keeps 9: 3. LOOP_ITER 0, 1 + 1 (fresh {},
        # started {0}): 5. LOOP_INIT 1, 1 + 2 (fresh {1}, started {0}): 8. LOOP_CHECK 1,
        # max 0, leaves to 8: 9. JMP: 10. LOOP_CHECK 0 keeps 9 and takes the body: 11.
        # LOOP_ITER 0 is an empty iteration, refused before it changes anything: 12.
        # The two kept paths reach CHAR b: 14. Both b states share the walk after b:
        # MATCH, 15.
        self.assert_walk_steps("(?:a{0})*b", 15)

    def test_optional_copies_charge_the_loops_carried(self):
        # a{0,2}b:  0 LOOP_INIT 0   1 SPLIT 2, 7   2 ITER_OPTIONAL 0   3 CHAR a
        #           4 SPLIT 5, 7   5 ITER_OPTIONAL 0   6 CHAR a   7 CHAR b   8 MATCH
        # From the start: LOOP_INIT 1 + 1 (fresh {0}); SPLIT 1; ITER_OPTIONAL 1 + 2
        # (fresh {0}, started {0}); CHAR a 1; then CHAR b 1: 8. After the first a:
        # SPLIT 1; ITER_OPTIONAL 1 + 1 (started {0}); CHAR a 1; CHAR b 1: 5. After the
        # second a: CHAR b, 1. After b: MATCH, 1. 15 in all.
        self.assert_walk_steps("a{0,2}b", 15)

    def test_mandatory_then_optional_copies(self):
        # a{1,2}b:  0 LOOP_INIT 0   1 ITER_MANDATORY 0   2 CHAR a   3 SPLIT 4, 6
        #           4 ITER_OPTIONAL 0   5 CHAR a   6 CHAR b   7 MATCH
        # From the start: LOOP_INIT 1 + 1; ITER_MANDATORY 1; CHAR a 1: 4. After the
        # first a: SPLIT 1; ITER_OPTIONAL 1 + 1; CHAR a 1; CHAR b 1: 5. After the
        # second a: 1. After b: 1. 11 in all.
        self.assert_walk_steps("a{1,2}b", 11)

    def assert_transition_checks(self, pattern: str, checks: int) -> None:
        program = analysis_program(pattern)
        with mock.patch.object(limits, "MAX_TRANSITION_CHECKS", checks):
            build_automaton(program, "match")
        with mock.patch.object(limits, "MAX_TRANSITION_CHECKS", checks - 1):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                build_automaton(program, "match")
        self.assert_budget_error(caught.exception, "MAX_TRANSITION_CHECKS", checks - 1)
        self.assertEqual(caught.exception.value, checks)

    def test_each_path_end_considered_for_a_state_is_one_check(self):
        # "ab": the start has one path end (CHAR a), a has one (CHAR b), b has one
        # (MATCH). 3 checks.
        self.assert_transition_checks("ab", 3)

    def test_path_ends_are_checked_again_for_every_state_that_reaches_them(self):
        # (?:a|ONLY_A|ONLY_A)b, program as in the walk test above: the start has three
        # ends, the three a's; each of the three a states has one, CHAR b; b has one,
        # MATCH. 3 + 3 + 1 = 7.
        self.assert_transition_checks("(?:a|" + ONLY_A + "|" + ONLY_A + ")b", 7)

    def test_path_ends_that_are_dropped_still_cost_a_check(self):
        # \Ba:  0 ASSERT NOT_WORD_BOUNDARY   1 CHAR a   2 MATCH
        # The start has two path ends at CHAR a, one per branch of \B. The first wants
        # a word character before, which the start of the string is not: dropped. The
        # second wants a non-word character after, and a is a word character: an empty
        # set, dropped. 2 checks, and no states.
        self.assert_transition_checks("\\Ba", 2)

    def test_wide_alternation_under_a_star_stops_on_transition_checks(self):
        # Regression from the second M3 review: 1,999 options under a star make 1,999
        # states, each with 2,000 path ends to consider, 4 million in all. Building
        # them took over 10 seconds with no limit reached. One option is ONLY_A, so
        # the options share no first item and are not all mergeable: CPython keeps
        # all 1,999 as one BRANCH.
        pattern = "(?:" + "|".join(["a"] * 1998 + [ONLY_A]) + ")*"
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(analysis_program(pattern), "match")
        self.assert_budget_error(caught.exception, "MAX_TRANSITION_CHECKS", 500_000)

    def test_many_loops_carried_stop_on_walk_steps(self):
        # Regression from the second M3 review: 2,000 loops initialised and never
        # entered, then 1,024 paths through ten empty alternations, each carrying all
        # of them through 400 more. Counting one step per instruction, this stayed
        # inside the budget and took 6 seconds per automaton, since each step copied
        # the set of loops carried.
        pattern = "a{0}" * 2000 + "(?:|)" * 10 + "a{0}" * 400
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(analysis_program(pattern), "match")
        self.assert_budget_error(caught.exception, "MAX_EPSILON_STEPS", 1_000_000)

    def test_character_set_work_is_counted_while_building(self):
        # "ab", one interval in each of [a], [b] and ANY. The start: [a] & ANY (2).
        # After a: the label [a] & ANY is remembered from before (0), then [b] & ANY
        # (2). After b: [b] & ANY, remembered (0). Total 4.
        program = analysis_program("ab")
        with mock.patch.object(limits, "MAX_CHARSET_WORK", 4):
            build_automaton(program, "match")
        with mock.patch.object(limits, "MAX_CHARSET_WORK", 3):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                build_automaton(program, "match")
        self.assert_budget_error(caught.exception, "MAX_CHARSET_WORK", 3)

    def test_character_set_work_through_an_assertion(self):
        # a$\nb:  0 CHAR a   1 ASSERT DOLLAR   2 CHAR \n   3 CHAR b   4 MATCH
        # Every set here has one interval. The start: [a] & ANY (2), whose result is
        # [a] itself. After a, the walk from 1: $ narrows ANY & ANY (2) before and
        # ANY & [\n] (2) after; then the end at CHAR \n: label [a] & ANY, remembered
        # (0); the program's [\n] is equal to the [\n] of $ but another object, so
        # meeting it costs its interval (1), then [\n] & [\n] (2). After \n: label
        # [\n] & ANY (2), then [b] & ANY (2). After b: [b] & ANY, remembered (0).
        # 2 + 2 + 2 + 1 + 2 + 2 + 2 = 13.
        program = analysis_program("a$\nb")
        with mock.patch.object(limits, "MAX_CHARSET_WORK", 13):
            build_automaton(program, "match")
        with mock.patch.object(limits, "MAX_CHARSET_WORK", 12):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                build_automaton(program, "match")
        self.assert_budget_error(caught.exception, "MAX_CHARSET_WORK", 12)
        self.assertEqual(caught.exception.value, 13)

    def test_large_equal_classes_cost_their_comparison(self):
        # Regression from the third M3 review: a 4,500-interval class, each state's
        # set equal to it but another object, so every remembered intersection
        # compared 4,500 intervals for free: 30 seconds before the transition checks
        # ran out. Now the first comparison of each object is charged.
        pattern = (
            "(?:[" + "".join(chr(0x100 + 2 * i) for i in range(4500)) + "](?:"
            + "|" * 900 + "))*"
        )
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(analysis_program(pattern), "match")
        self.assertIn(
            caught.exception.limit,
            (limits.LIMIT_NAMES["MAX_CHARSET_WORK"], limits.LIMIT_NAMES["MAX_TRANSITION_CHECKS"]),
        )

    def test_long_walks_stop_on_the_step_budget(self):
        # Regression from the M3 review: every other limit holds here (1,024 paths
        # from each a state, about 3,000 SAVE instructions on each), yet without a
        # bound on walk length building T took minutes. 1,024 * 3,000 is over the
        # 1,000,000 steps allowed.
        pattern = "(?:" + "|".join(["a"] * 50) + ")" + "(?:|)" * 10 + "()" * 1500 + "b"
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            build_automaton(analysis_program(pattern), "match")
        self.assert_budget_error(caught.exception, "MAX_EPSILON_STEPS", 1_000_000)


class AcceptOrderTests(unittest.TestCase):
    """docs/05-architecture.md section 4.4: one Accept per epsilon path to MATCH, in
    priority order, even when two are equal."""

    def test_two_equal_paths_from_the_start_give_two_initial_accepts(self):
        # (?:|):  0 SPLIT 1,2   1 JMP 2   2 MATCH
        # Two paths reach MATCH with nothing required on either side.
        automaton = build_automaton(analysis_program("(?:|)"), "match")
        self.assertEqual(
            list(automaton.initial_accepts), [Accept(None, ANY, True), Accept(None, ANY, True)]
        )

    def test_two_equal_paths_after_a_state_give_two_accepts(self):
        # a(?:|):  0 CHAR a   1 SPLIT 2,3   2 JMP 3   3 MATCH
        automaton = build_automaton(analysis_program("a(?:|)"), "match")
        self.assertEqual(
            list(automaton.accepts[0]), [Accept(SET_A, ANY, True), Accept(SET_A, ANY, True)]
        )

    def test_accepts_follow_priority_order(self):
        # a(?:$|\b):  0 CHAR a   1 SPLIT 2,4   2 ASSERT DOLLAR   3 JMP 5
        #             4 ASSERT WORD_BOUNDARY   5 MATCH
        # First option: $ wants a newline or the end next. Second option: \b after a
        # word character a wants a non-word character or the end next; its other
        # branch wants a non-word character before, which a is not, so it is dropped.
        program = analysis_program("a(?:$|\\b)")
        automaton = build_automaton(program, "match")
        self.assertEqual(
            list(automaton.accepts[0]),
            [
                Accept(SET_A, CharSet.of("\n"), True),
                Accept(SET_A, program.word.negate(), True),
            ],
        )


class DeterminismTests(unittest.TestCase):
    def test_building_twice_gives_equal_automata(self):
        for pattern in ("(a+)+|(a|a)*b", "(?:\\b|\\B)a*$", "((a*)*)*b{2,3}"):
            for mode in ("match", "search"):
                with self.subTest(pattern=pattern, mode=mode):
                    first = build_automaton(analysis_program(pattern), mode)
                    second = build_automaton(analysis_program(pattern), mode)
                    for field in (
                        "states",
                        "transitions",
                        "initial",
                        "accepts",
                        "initial_accepts",
                        "retry",
                    ):
                        self.assertEqual(
                            getattr(first, field), getattr(second, field), field
                        )


class CountConsumptionsTests(unittest.TestCase):
    """Paths of T labelled ``text[:i]`` ending outside RETRY in a state whose set
    contains ``text[i]``, counted by hand from the automata worked out above."""

    def assert_counts(self, pattern: str, text: str, expected, mode: str = "match"):
        automaton = build_automaton(analysis_program(pattern), mode)
        self.assertEqual(count_consumptions(automaton, text), tuple(expected))

    def test_empty_text_has_no_positions(self):
        self.assert_counts("a*", "", ())

    def test_star_has_one_path_per_position(self):
        self.assert_counts("a*", "aaa", (1, 1, 1))

    def test_nested_plus_doubles_per_character(self):
        # Initial [a1]; every state goes to a1 and a2: 1, 2, 4 paths.
        self.assert_counts("(a+)+", "aa", (1, 2))
        self.assert_counts("(a+)+", "aaa", (1, 2, 4))

    def test_alternation_of_one_letter_counts_both_options(self):
        # Initial [a, ONLY_A's state], both containing a.
        self.assert_counts("a|" + ONLY_A, "a", (2,))
        # Initial [p, q]; p and q each go to p and q: 2, then 4.
        self.assert_counts("(a|" + ONLY_A + ")*", "aa", (2, 4))

    def test_alternation_of_one_letter_written_twice_has_one_state(self):
        # CPython parses a|a as LITERAL a, then BRANCH of two empty options: one CHAR
        # a, reached by one path from the start.
        self.assert_counts("a|a", "a", (1,))

    def test_search_adds_paths_through_retry(self):
        # 'a' on "ba": position 0, only state a, which does not contain b: 0.
        # Position 1: RETRY -> a on b: 1 (RETRY -> RETRY ends in RETRY, not counted).
        self.assert_counts("a", "ba", (0, 1), mode="search")
        # 'a' on "aa": position 1 has RETRY -> a; a itself has no edges.
        self.assert_counts("a", "aa", (1, 1), mode="search")
        # (a+)+ on "aa": position 1 has a1 -> a1, a1 -> a2, RETRY -> a1.
        self.assert_counts("(a+)+", "aa", (1, 3), mode="search")

    def test_empty_iterations_multiply_initial_paths(self):
        # Initial [b1, a, b2]: two contain b. After a: a -> b1, a -> b2.
        self.assert_counts("(?:|a)*b", "b", (2,))
        self.assert_counts("(?:|a)*b", "ab", (1, 2))
        self.assert_counts("((?:)*)*b", "b", (3,))
        # Initial [a1]; a1 -> a1..a4 and a1 -> a1..a3 respectively.
        self.assert_counts("((a*)*)*", "aa", (1, 4))
        self.assert_counts("(?:(?:a|)*)*", "aa", (1, 3))
        # Initial [a1, b1, b2]; a1 -> a1, a2, b1, b2; each a copy reaches b1 and b2.
        self.assert_counts("(a*)*b", "aab", (1, 2, 4))
        # Initial [a1, a2, b1, b2]; each a copy reaches b1 and b2.
        self.assert_counts("(a*)+b", "b", (2,))
        self.assert_counts("(a*)+b", "ab", (2, 4))
        # Initial [p, q, b1, b2]; p reaches b1 and b2, q reaches b1. On "ab": 2 + 1.
        # On "aab" the paths on "a" ending in p or q are p p, p q and q q, which go on
        # to b by 2 + 1 + 1.
        self.assert_counts("(a*){1,2}b", "ab", (2, 3))
        self.assert_counts("(a*){1,2}b", "aab", (2, 3, 4))

    def test_lazy_loop_counts(self):
        self.assert_counts("(?:a|b)*?c", "abc", (1, 1, 1))

    def test_boundaries_after_retry(self):
        # \ba: RETRY -> a needs a non-word previous character.
        self.assert_counts("\\ba", "ba", (0, 0), mode="search")
        self.assert_counts("\\ba", " a", (0, 1), mode="search")
        # \Ba: RETRY -> a needs a word previous character.
        self.assert_counts("\\Ba", "ba", (0, 1), mode="search")

    def test_dollar_over_approximates(self):
        # T allows a, \n, b in a row: 1 path at each position. The matcher gives
        # (1, 0, 0): $ at position 1 of "a\nb" fails because that \n is not last.
        # docs/04-theory.md section 7: T may only count more, never less.
        self.assert_counts("a$\nb", "a\nb", (1, 1, 1))


if __name__ == "__main__":
    unittest.main()
