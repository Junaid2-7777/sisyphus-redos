"""The ambiguity tests: ``ambiguity.analyse`` classifies an automaton as finitely,
polynomially or exponentially ambiguous exactly as docs/04-theory.md section 5 defines
the three classes, and every finding it reports is a real witness.

What this module proves:

- Hand-built automata with a known class get that class: no cycles, unambiguous loops,
  finitely ambiguous automata with cycles, polynomial of degree 1, 2 and 3, and
  exponential (docs/06-test-plan.md section 4.5). Several cases differ from an
  ambiguous one only in their labels, so a test that ignored labels would fail them.
- The degree is the largest number of IDA findings that can follow one another, each
  starting at a state the previous one's ``q`` can reach, and the chain is a longest
  such sequence of findings, in order (docs/05-architecture.md section 5.3, step 3).
  ``a*a*b*b*`` has degree 2 although its two findings share no component.
- Every ``EdaFinding`` and ``IdaFinding`` is checked against the automaton: its paths
  use real transitions, have equal lengths, start and end where the definition says,
  and its labels are exactly the per-step intersections. Pumping the finding's word is
  then counted by brute force: an EDA word read ``k`` times gives at least ``2**k``
  paths from the state back to itself, an IDA word read ``k`` times at least ``k``
  paths from ``p`` to ``q``.
- Going over ``MAX_PAIR_NODES`` or ``MAX_TRIPLE_NODES`` raises
  ``AnalysisBudgetExceeded`` instead of answering "finite".
- On small random automata the class and the degree agree with an independent oracle
  that decides the definitions of section 5 by brute-force path counting.

Where expected values come from:

- Every class, degree and chain of a hand-built automaton is worked out by hand from
  the definitions in docs/04-theory.md section 5; the comment above each case gives the
  argument. None was obtained by running ``sisyphus.ambiguity``.
- The oracle (``Oracle`` below) shares no code with ``sisyphus.ambiguity``. It counts
  paths for every word at once with the transition monoid of the automaton (see its
  docstring for why that is exact). ``TestOracle`` checks it against the hand-worked
  cases before it is trusted with random ones.

Automata are built directly as ``automaton.Automaton`` values with the fields of
docs/05-architecture.md section 4.4. Each hand-built automaton keeps the invariants
``build_automaton`` guarantees: every state is reachable from ``initial``, states are
numbered in breadth-first discovery order, and every label is a non-empty subset of its
source's set. There is at most one transition from one state to another, as in an
automaton built from a program, where two arrivals at one key go to two copies.
"""

from __future__ import annotations

import contextlib
import random
import unittest
from typing import (
    Dict,
    FrozenSet,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Sequence,
    Set,
    Tuple,
)
from unittest import mock

from sisyphus import ambiguity, limits
from sisyphus.ambiguity import analyse
from sisyphus.automaton import Automaton, State, Transition, build_automaton
from sisyphus.charset import CharSet
from sisyphus.errors import AnalysisBudgetExceeded, SisyphusError
from sisyphus.parser import parse
from sisyphus.program import build_program
from tests import support

# Labels in hand-built automata are drawn from these letters, or are ``ANY``. The
# oracle reads one representative of each class of characters the labels cannot tell
# apart: each of these letters, and "z" for every character outside them.
LABEL_LETTERS = "abc"
ORACLE_ALPHABET = LABEL_LETTERS + "z"

KINDS = ("finite", "polynomial", "exponential")

Edge = Tuple[int, str, int]
Matrix = Tuple[Tuple[int, ...], ...]


def _label(chars: str) -> CharSet:
    if chars == "ANY":
        return CharSet.ANY
    if not chars or any(char not in LABEL_LETTERS for char in chars):
        raise ValueError("label %r is outside the test alphabet" % chars)
    return CharSet.of(chars)


def build(
    edges: Sequence[Edge],
    state_count: Optional[int] = None,
    initial: Tuple[int, ...] = (0,),
    retry: Optional[int] = None,
) -> Automaton:
    """An ``Automaton`` from ``(source, chars, target)`` triples, in priority order.

    ``chars`` is the label's characters, or ``"ANY"``. A state's ``charset`` is the
    union of its outgoing labels (``a`` if it has none), so every label is a subset of
    it. The ``retry`` state, if any, is the ``RETRY`` state: instruction ``None`` and
    set ``ANY``. Accepts are empty: the analysis does not read them.
    """
    if state_count is None:
        ids = [source for source, _, _ in edges] + [target for _, _, target in edges]
        state_count = max(ids + list(initial)) + 1
    outgoing: List[List[Transition]] = [[] for _ in range(state_count)]
    seen_pairs: Set[Tuple[int, int]] = set()
    for source, chars, target in edges:
        if (source, target) in seen_pairs:
            raise ValueError("two transitions %d -> %d" % (source, target))
        seen_pairs.add((source, target))
        outgoing[source].append(Transition(target=target, label=_label(chars)))
    states = []
    for state_id in range(state_count):
        if state_id == retry:
            states.append(State(instruction=None, charset=CharSet.ANY, copy=1))
            continue
        charset = CharSet.EMPTY
        for transition in outgoing[state_id]:
            charset = charset.union(transition.label)
        if charset.is_empty():
            charset = CharSet.of("a")
        states.append(State(instruction=state_id, charset=charset, copy=1))
    _require_breadth_first_numbering(initial, outgoing, state_count)
    return Automaton(
        states=tuple(states),
        transitions=tuple(tuple(transitions) for transitions in outgoing),
        initial=tuple(initial),
        accepts=tuple(() for _ in range(state_count)),
        initial_accepts=(),
        retry=retry,
    )


def _require_breadth_first_numbering(
    initial: Sequence[int], outgoing: Sequence[Sequence[Transition]], count: int
) -> None:
    """Guard on the hand-built cases themselves: ``build_automaton`` numbers states in
    breadth-first discovery order and every state is reachable (section 5.2)."""
    order: List[int] = []
    for state in initial:
        if state not in order:
            order.append(state)
    index = 0
    while index < len(order):
        for transition in outgoing[order[index]]:
            if transition.target not in order:
                order.append(transition.target)
        index += 1
    if order != list(range(count)):
        raise ValueError("states are not numbered in discovery order: %r" % order)


def renumbered(edges: Sequence[Edge], state_count: int) -> List[Edge]:
    """Drop the states unreachable from 0 and number the rest in breadth-first
    discovery order, keeping each source's edge order."""
    outgoing: Dict[int, List[Edge]] = {state: [] for state in range(state_count)}
    for edge in edges:
        outgoing[edge[0]].append(edge)
    new_id = {0: 0}
    queue = [0]
    index = 0
    while index < len(queue):
        for _, _, target in outgoing[queue[index]]:
            if target not in new_id:
                new_id[target] = len(new_id)
                queue.append(target)
        index += 1
    result = []
    for state in queue:
        for source, chars, target in outgoing[state]:
            result.append((new_id[source], chars, new_id[target]))
    return result


def label_table(automaton: Automaton) -> Dict[Tuple[int, int], CharSet]:
    table = {}
    for source, transitions in enumerate(automaton.transitions):
        for transition in transitions:
            table[(source, transition.target)] = transition.label
    return table


def count_paths(automaton: Automaton, source: int, target: int, word: str) -> int:
    """Brute force: the number of paths from ``source`` to ``target`` labelled
    ``word``, by dynamic programming over the states, one character at a time."""
    counts = [0] * len(automaton.states)
    counts[source] = 1
    for char in word:
        code_point = ord(char)
        following = [0] * len(counts)
        for state, count in enumerate(counts):
            if count:
                for transition in automaton.transitions[state]:
                    if transition.label.contains(code_point):
                        following[transition.target] += count
        counts = following
    return counts[target]


def word_of(labels: Sequence[CharSet]) -> str:
    return "".join(chr(label.sample()) for label in labels)


# ---------------------------------------------------------------------------------
# The oracle.


class OracleResult(NamedTuple):
    kind: str
    degree: Optional[int]
    components: Tuple[FrozenSet[int], ...]
    ida_component_pairs: FrozenSet[Tuple[FrozenSet[int], FrozenSet[int]]]


class Oracle:
    """Decides the definitions of docs/04-theory.md section 5 by counting paths.

    For a non-empty word ``w`` let ``M(w)[s][t]`` be the number of paths from ``s`` to
    ``t`` labelled ``w``, capped at 2. ``M(uv) = M(u) M(v)`` with the products and sums
    capped at 2, because capping at 2 commutes with adding and multiplying natural
    numbers. So the set of all ``M(w)`` is the closure of the one-letter matrices
    under multiplication: a finite set, at most ``3 ** (n * n)`` matrices, found by a
    breadth-first search. Letters that every label treats alike give equal matrices,
    so one letter per class (``ORACLE_ALPHABET``) covers every word.

    Then, straight from the definitions:

    - EDA holds when some ``M(w)[q][q]`` is 2: two paths from ``q`` to ``q`` on ``w``.
    - IDA holds for ``p != q`` when some ``M(w)`` has ``[p][p]``, ``[p][q]`` and
      ``[q][q]`` all at least 1.
    - The degree is the largest ``d`` with IDA pairs ``(p1, q1), ..., (pd, qd)`` where
      each ``q(i)`` reaches ``p(i+1)`` (or is it): the crossings can follow one another,
      each on its own stretch of input (section 5, "Degree"). The pairs are states, not
      components, and the links are plain reachability.

    The search is exact over all word lengths, so its answers are not limited to short
    witnesses. ``None`` is returned if the monoid outgrows ``cap``.
    """

    def __init__(self, cap: int = 20_000) -> None:
        self.cap = cap

    def decide(self, automaton: Automaton) -> Optional[OracleResult]:
        count = len(automaton.states)
        monoid = self._monoid(automaton, count)
        if monoid is None:
            return None
        components = self._components(automaton, count)
        component_of = {}
        for component in components:
            for state in component:
                component_of[state] = component
        eda = any(matrix[q][q] >= 2 for matrix in monoid for q in range(count))
        ida_pairs = set()
        for matrix in monoid:
            for p in range(count):
                if not matrix[p][p]:
                    continue
                for q in range(count):
                    if q != p and matrix[p][q] and matrix[q][q]:
                        ida_pairs.add((p, q))
        component_pairs = frozenset(
            (component_of[p], component_of[q])
            for p, q in ida_pairs
            if component_of[p] != component_of[q]
        )
        if eda:
            return OracleResult("exponential", None, components, component_pairs)
        if not ida_pairs:
            return OracleResult("finite", None, components, component_pairs)
        reach = self._reach(automaton, count)
        pairs = sorted(ida_pairs)
        # Without EDA, q never reaches p back, so the pairs linked by reachability form
        # an acyclic graph: len(pairs) rounds of relaxation give every longest chain.
        longest = {pair: 1 for pair in pairs}
        for _ in range(len(pairs)):
            for first in pairs:
                for second in pairs:
                    if second[0] in reach[first[1]] and longest[second] + 1 > longest[first]:
                        longest[first] = longest[second] + 1
        degree = max(longest.values())
        return OracleResult("polynomial", degree, components, component_pairs)

    def _monoid(self, automaton: Automaton, count: int) -> Optional[Set[Matrix]]:
        letters = []
        for char in ORACLE_ALPHABET:
            rows = []
            for source in range(count):
                row = [0] * count
                for transition in automaton.transitions[source]:
                    if transition.label.contains(ord(char)):
                        row[transition.target] = min(2, row[transition.target] + 1)
                rows.append(tuple(row))
            letters.append(tuple(rows))
        found = set(letters)
        queue = list(found)
        index = 0
        while index < len(queue):
            matrix = queue[index]
            index += 1
            for letter in letters:
                product = _multiply(matrix, letter, count)
                if product not in found:
                    if len(found) >= self.cap:
                        return None
                    found.add(product)
                    queue.append(product)
        return found

    @staticmethod
    def _reach(automaton: Automaton, count: int) -> List[Set[int]]:
        """For each state, the states it reaches, itself included."""
        reach = []
        for source in range(count):
            seen = {source}
            stack = [source]
            while stack:
                state = stack.pop()
                for transition in automaton.transitions[state]:
                    if transition.target not in seen:
                        seen.add(transition.target)
                        stack.append(transition.target)
            reach.append(seen)
        return reach

    @staticmethod
    def _components(automaton: Automaton, count: int) -> Tuple[FrozenSet[int], ...]:
        reach = Oracle._reach(automaton, count)
        components = []
        assigned: Set[int] = set()
        for state in range(count):
            if state in assigned:
                continue
            component = frozenset(
                other for other in reach[state] if state in reach[other]
            )
            assigned |= component
            components.append(component)
        return tuple(components)


def _multiply(left: Matrix, right: Matrix, count: int) -> Matrix:
    rows = []
    for i in range(count):
        row = []
        for j in range(count):
            total = 0
            for k in range(count):
                if left[i][k] and right[k][j]:
                    total += left[i][k] * right[k][j]
                    if total >= 2:
                        total = 2
                        break
            row.append(total)
        rows.append(tuple(row))
    return tuple(rows)


ORACLE = Oracle()


# ---------------------------------------------------------------------------------
# Hand-worked cases. Each comment gives the argument for the expected class.


class Case(NamedTuple):
    edges: Tuple[Edge, ...]
    kind: str
    degree: Optional[int] = None
    # The expected chain as (p's component, q's component) per finding, first finding
    # first, or None where it is not pinned.
    chain: Optional[Tuple[Tuple[Tuple[int, ...], Tuple[int, ...]], ...]] = None
    state_count: Optional[int] = None
    initial: Tuple[int, ...] = (0,)
    retry: Optional[int] = None

    def automaton(self) -> Automaton:
        return build(self.edges, self.state_count, self.initial, self.retry)


# No cycles: every path has length at most the number of states.
SINGLE_STATE = Case((), "finite", state_count=1)
STRAIGHT_LINE = Case(((0, "a", 1), (1, "b", 2)), "finite")
# Two paths on "aa" (via 1 and via 2) and none longer.
ACYCLIC_DIAMOND = Case(
    ((0, "a", 1), (0, "a", 2), (1, "a", 3), (2, "a", 3)), "finite"
)

# a*: one path per word.
SELF_LOOP = Case(((0, "a", 0),), "finite")
# A deterministic 3-cycle: one path per word.
DETERMINISTIC_CYCLE = Case(((0, "a", 1), (1, "a", 2), (2, "a", 0)), "finite")
# On a^n there are exactly two paths (0 1 1 ... and 0 2 2 ...). 1 and 2 cannot reach
# each other, so no IDA pair exists, and each loop is deterministic, so no EDA.
TWO_LOOPS_NEVER_REJOIN = Case(
    ((0, "a", 1), (0, "a", 2), (1, "a", 1), (2, "a", 2)), "finite"
)
# The same with the second loop on b: one path on a^n, one on a b^n.
TWO_LOOPS_DIFFERENT_LETTERS = Case(
    ((0, "a", 1), (0, "a", 2), (1, "a", 1), (2, "b", 2)), "finite"
)
# Two ways into one loop: two paths on "aa b^n", never more. The fork is not on a cycle.
DIAMOND_INTO_LOOP = Case(
    ((0, "a", 1), (0, "a", 2), (1, "a", 3), (2, "a", 3), (3, "b", 3)), "finite"
)
# (ab|ac)*: after "a" the pair product is at (1, 2), whose next labels b and c share
# nothing, so two paths never return to 0 together. One component, so no IDA search.
FORK_THAT_CANNOT_REJOIN = Case(
    ((0, "a", 1), (0, "a", 2), (1, "b", 0), (2, "c", 0)), "finite"
)
# (aa|bb)*: the two branches start on different letters, so never run together.
BRANCHES_ON_DIFFERENT_LETTERS = Case(
    ((0, "a", 1), (0, "b", 2), (1, "a", 0), (2, "b", 0)), "finite"
)
# a*b*: a word in a* and b* at once is empty, so no w loops at 0 and at 1.
LOOPS_ON_A_THEN_B = Case(((0, "a", 0), (0, "b", 1), (1, "b", 1)), "finite")
# The crossing reads a, but q's loop reads only b: w would have to be in a* and b*.
CROSSING_ON_A_INTO_B_LOOP = Case(((0, "a", 0), (0, "a", 1), (1, "b", 1)), "finite")
# p loops on [ab], q on [bc], the crossing on [ac]. Every step of w is read by p's loop
# and by q's loop, so is b; the crossing step must also be in [ac]: nothing.
CROSSING_LABEL_DISJOINT_FROM_COMMON_LETTER = Case(
    ((0, "ab", 0), (0, "ac", 1), (1, "bc", 1)), "finite"
)
# P = {0, 1} reads (ab)* from 0 and (ba)* from 1; Q = {2, 3} reads (ba)* from 2 and
# (ab)* from 3. The only crossing is 1 -b-> 2, and 2 reads only b. For p = 1, w is in
# (ba)+, so every b of w is followed by an a, which 2 cannot read. For p = 0, w is in
# (ab)+, so the crossing must read the last letter of w and the path ends at 2; but
# q = 2 needs w in (ba)+, which starts with b, not a. So no IDA pair.
OUT_OF_PHASE_CROSSING = Case(
    ((0, "a", 1), (1, "b", 0), (1, "b", 2), (2, "b", 3), (3, "a", 2)), "finite"
)

# a*a*: w = a, paths 0 0, 0 1, 1 1. a^n has n + 1 paths. Two components, one edge.
TWO_LOOPS_CHAINED = Case(
    ((0, "a", 0), (0, "a", 1), (1, "a", 1)), "polynomial", 1, (((0,), (1,)),)
)
# The crossing passes through state 1, which is on no cycle: w = aa, path 0 1 2.
CROSSING_THROUGH_ACYCLIC_STATE = Case(
    ((0, "a", 0), (0, "a", 1), (1, "a", 2), (2, "a", 2)), "polynomial", 1, (((0,), (2,)),)
)
# p loops on [ab], q on [bc], the crossing on b: w = b^n works. Every step of the
# finding reads p's loop, q's loop and the same step of the crossing path, so every
# label of the finding is [ab] & [ab] & [bc] or [ab] & b & [bc], which is b.
CROSSING_ON_COMMON_LETTER = Case(
    ((0, "ab", 0), (0, "b", 1), (1, "bc", 1)), "polynomial", 1, (((0,), (1,)),)
)
# a*a*a*: pairs (0, 1), (1, 2) and (0, 2) are IDA; the longest chain 0, 1, 2 has two.
THREE_LOOPS_CHAINED = Case(
    ((0, "a", 0), (0, "a", 1), (1, "a", 1), (1, "a", 2), (2, "a", 2)),
    "polynomial",
    2,
    (((0,), (1,)), ((1,), (2,)),),
)
# a*a*a*a*: three edges on the chain 0, 1, 2, 3.
FOUR_LOOPS_CHAINED = Case(
    (
        (0, "a", 0),
        (0, "a", 1),
        (1, "a", 1),
        (1, "a", 2),
        (2, "a", 2),
        (2, "a", 3),
        (3, "a", 3),
    ),
    "polynomial",
    3,
    (((0,), (1,)), ((1,), (2,)), ((2,), (3,)),),
)
# Components {0, 1} and {2, 3}, each a 2-cycle on a, joined by 1 -a-> 2. Inside a
# component every state has one transition back into it, so no EDA. p = 0, q = 2,
# w = aa: 0 1 0, 0 1 2, 2 3 2.
TWO_CYCLES_CHAINED = Case(
    ((0, "a", 1), (1, "a", 0), (1, "a", 2), (2, "a", 3), (3, "a", 2)),
    "polynomial",
    1,
    (((0, 1), (2, 3)),),
)
# Components {0, 1} and {2, 3}, 2-cycles on a, joined by 0 -a-> 2. Every path from 0
# to 2 has odd length and every cycle at 0 even length, so the pair (0, 2) alone is
# not IDA; (1, 2) is, with w = aa: 1 0 1, 1 0 2, 2 3 2. An analysis that tried only
# the first state of each component would answer "finite".
CROSSING_FROM_THE_OTHER_PHASE = Case(
    ((0, "a", 1), (0, "a", 2), (1, "a", 0), (2, "a", 3), (3, "a", 2)),
    "polynomial",
    1,
    (((0, 1), (2, 3)),),
)
# A 2-cycle then a 3-cycle: w must have a length that both cycles divide, so the
# shortest witness is a^6 (p = 0, q = 2: 0 1 0 1 0 1 2). A search that only tried
# short words would miss it.
CYCLES_OF_LENGTH_TWO_AND_THREE = Case(
    ((0, "a", 1), (1, "a", 0), (1, "a", 2), (2, "a", 3), (3, "a", 4), (4, "a", 2)),
    "polynomial",
    1,
    (((0, 1), (2, 3, 4)),),
)
# All loops on a. A = 0, B = 1, C1 = 2, D = 3, C2 = 4. Branches A B D and
# A C1 C2 D. Every later loop is reachable from every earlier one on a's, so every
# such pair is IDA, and the longest chain is the long branch: three edges.
DIAMOND_OF_LOOPS = Case(
    (
        (0, "a", 0),
        (0, "a", 1),
        (0, "a", 2),
        (1, "a", 1),
        (1, "a", 3),
        (2, "a", 2),
        (2, "a", 4),
        (3, "a", 3),
        (4, "a", 4),
        (4, "a", 3),
    ),
    "polynomial",
    3,
    (((0,), (2,)), ((2,), (4,)), ((4,), (3,)),),
)
# The same diamond, but C1 and C2 loop on b while A, B, D loop on a and every crossing
# reads a. IDA needs a word looping at both ends, so any pair with one b-loop and one
# a-loop fails, and so does C1 -> C2 (both loop on b, the crossing reads a). The IDA
# pairs are (A, B), (B, D), (A, D): the long branch exists in the component graph but
# carries no IDA edge, and the degree is 2 along A B D.
DIAMOND_WITH_LABELS = Case(
    (
        (0, "a", 0),
        (0, "a", 1),
        (0, "a", 2),
        (1, "a", 1),
        (1, "a", 3),
        (2, "b", 2),
        (2, "a", 4),
        (3, "a", 3),
        (4, "b", 4),
        (4, "a", 3),
    ),
    "polynomial",
    2,
    (((0,), (1,)), ((1,), (3,)),),
)
# Search mode of a+: state 0 is CHAR a looping on a, state 1 is RETRY, last in
# initial, entering 0 on ANY and then looping on ANY, in that priority order (section
# 5.2, "Search mode": the edges from the program start come first, the edge to itself
# last). With w = a: 1 1, 1 0, 0 0. RETRY is p, the a-loop q.
RETRY_BEFORE_LOOP = Case(
    ((0, "a", 0), (1, "ANY", 0), (1, "ANY", 1)),
    "polynomial",
    1,
    (((1,), (0,)),),
    initial=(0, 1),
    retry=1,
)

# a*a*b*b*: IDA pairs (0, 1) on a and (2, 3) on b; no pair mixes the a-loops with the
# b-loops, since no word loops on both. The two findings share no component, but 1
# reaches 2 (on b), so they chain: on a^n b^n the first crossing has n + 1 places and
# the second n + 1, giving (n + 1)^2 paths. Degree 2. Regression: a chain that only
# joined findings sharing a component reported degree 1 here.
TWO_FINDINGS_LINKED_BY_A_PATH = Case(
    (
        (0, "a", 0),
        (0, "a", 1),
        (1, "a", 1),
        (1, "b", 2),
        (2, "b", 2),
        (2, "b", 3),
        (3, "b", 3),
    ),
    "polynomial",
    2,
    (((0,), (1,)), ((2,), (3,))),
)
# The same link through a state on no cycle: 1 -c-> 2 -c-> 3, then the b-loops.
TWO_FINDINGS_LINKED_THROUGH_AN_ACYCLIC_STATE = Case(
    (
        (0, "a", 0),
        (0, "a", 1),
        (1, "a", 1),
        (1, "c", 2),
        (2, "c", 3),
        (3, "b", 3),
        (3, "b", 4),
        (4, "b", 4),
    ),
    "polynomial",
    2,
    (((0,), (1,)), ((3,), (4,))),
)
# Two findings on separate branches: c then a*a*, or b then b*b*. 3 cannot reach 2, so
# no word crosses twice. Degree 1.
TWO_FINDINGS_ON_SEPARATE_BRANCHES = Case(
    (
        (0, "c", 1),
        (0, "b", 2),
        (1, "a", 1),
        (1, "a", 3),
        (2, "b", 2),
        (2, "b", 4),
        (3, "a", 3),
        (4, "b", 4),
    ),
    "polynomial",
    1,
)

# (a+)+ shape: from 0 on "aa", 0 0 0 and 0 1 0.
# The crossing starts at the second state of a two-state component: 0 -b-> 1 -c-> 0,
# with 1 looping on a and crossing on a to 2, which loops on a. (1, 2) is an IDA pair
# on "a"; (0, 2) is not, since 0 reads only b and 2 only a. No EDA: the pair product of
# {0, 1} from its diagonal has only (0, 0) and (1, 1). Degree 1.
CROSSING_FROM_THE_SECOND_STATE_OF_A_COMPONENT = Case(
    ((0, "b", 1), (1, "c", 0), (1, "a", 1), (1, "a", 2), (2, "a", 2)),
    "polynomial",
    1,
    (((0, 1), (2,)),),
)

# Two separate copies of a*a*, from two initial states: 0 -> 2 and 1 -> 3. Tarjan's
# algorithm, started from 0, then 1, finishes {2}, {0}, {3}, {1}. Both findings give a
# chain of length 1; the chain starts from the component finished first among those,
# {0}, so it is (0, 2).
TWO_SEPARATE_FINDINGS = Case(
    ((0, "a", 0), (0, "a", 2), (1, "a", 1), (1, "a", 3), (2, "a", 2), (3, "a", 3)),
    "polynomial",
    1,
    (((0,), (2,)),),
    initial=(0, 1),
)

# One loop crossing into two loops: 0 to 1 and 0 to 2, all on a. Tarjan's algorithm
# from 0 follows 0 -> 1 first and finishes {1}, {2}, {0}. ida is ordered by q's
# component from the last finished, so it is [(0, 2), (0, 1)], and the chain takes the
# first: (0, 2).
ONE_LOOP_INTO_TWO = Case(
    ((0, "a", 0), (0, "a", 1), (0, "a", 2), (1, "a", 1), (2, "a", 2)),
    "polynomial",
    1,
    (((0,), (2,)),),
)

# A crossing from 0 into 1 on a, with a dead end 0 -b-> 2 the middle path may not take.
MIDDLE_PATH_WITH_A_DEAD_END = Case(
    ((0, "a", 0), (0, "a", 1), (1, "a", 1), (0, "b", 2)),
    "polynomial",
    1,
    (((0,), (1,)),),
)

LOOP_AND_TWO_CYCLE = Case(((0, "a", 0), (0, "a", 1), (1, "a", 0)), "exponential")
# Two copies of one state, each going to both copies: on "aa" from 0, 0 0 0 and
# 0 1 0.
TWO_COPIES = Case(
    ((0, "a", 0), (0, "a", 1), (1, "a", 0), (1, "a", 1)), "exponential"
)
# (a|a)* after the fork: 0 1 0 and 0 2 0 on "aa".
TWO_PARALLEL_CYCLES = Case(
    ((0, "a", 1), (0, "a", 2), (1, "a", 0), (2, "a", 0)), "exponential"
)
# The fork reads a ([a] and [ac] share a), the paths rejoin on b ([ab] and [bc] share
# b): 0 1 0 and 0 2 0 both read "ab".
FORK_THAT_REJOINS_ON_COMMON_LETTER = Case(
    ((0, "a", 1), (0, "ac", 2), (1, "ab", 0), (2, "bc", 0)), "exponential"
)
# The fork and the rejoin are on one cycle: 0 1 3 0 and 0 2 3 0 both read "aab".
DIAMOND_ON_CYCLE = Case(
    ((0, "a", 1), (0, "a", 2), (1, "a", 3), (2, "a", 3), (3, "b", 0)), "exponential"
)
# The EDA component {1, 2} is reached after a b: 1 1 1 and 1 2 1 on "aa".
EDA_AFTER_PREFIX = Case(
    ((0, "b", 1), (1, "a", 1), (1, "a", 2), (2, "a", 1)), "exponential"
)
# a*(a+)+: the IDA pair (0, 1) does not matter, because EDA holds in {1, 2}.
EDA_AFTER_IDA = Case(
    ((0, "a", 0), (0, "a", 1), (1, "a", 1), (1, "a", 2), (2, "a", 1)), "exponential"
)

# ---------------------------------------------------------------------------------
# Checks shared by every test.


class AmbiguityAssertions(unittest.TestCase):
    def analyse_case(self, case: Case):
        automaton = case.automaton()
        result = analyse(automaton)
        self.assertEqual(result.kind, case.kind)
        self.assertEqual(result.degree, case.degree)
        if case.chain is not None:
            components = Oracle._components(automaton, len(automaton.states))
            component_of = {state: c for c in components for state in c}
            self.assertEqual(
                [(component_of[f.p], component_of[f.q]) for f in result.chain],
                [(frozenset(p), frozenset(q)) for p, q in case.chain],
            )
        self.assert_consistent(automaton, result)
        return result

    def assert_consistent(self, automaton: Automaton, result) -> None:
        """Every field fits docs/05-architecture.md section 5.3, whatever the class."""
        self.assertIn(result.kind, KINDS)
        self.assertIsInstance(result.eda, tuple)
        self.assertIsInstance(result.ida, tuple)
        self.assertIsInstance(result.chain, tuple)
        components = Oracle._components(automaton, len(automaton.states))
        component_of = {}
        for component in components:
            for state in component:
                component_of[state] = component
        if result.kind == "finite":
            self.assertIsNone(result.degree)
            self.assertEqual(result.eda, ())
            self.assertEqual(result.ida, ())
            self.assertEqual(result.chain, ())
        elif result.kind == "polynomial":
            self.assertIsInstance(result.degree, int)
            self.assertGreaterEqual(result.degree, 1)
            self.assertEqual(result.eda, ())
            self.assert_chain(automaton, result)
        else:
            self.assertIsNone(result.degree)
            self.assertEqual(result.chain, ())
            self.assertGreaterEqual(len(result.eda), 1)
        finding_components = [component_of[finding.state] for finding in result.eda]
        self.assertEqual(len(finding_components), len(set(finding_components)))
        for finding in result.eda:
            self.assert_eda_finding(automaton, finding)
        finding_pairs = [
            (component_of[finding.p], component_of[finding.q]) for finding in result.ida
        ]
        self.assertEqual(len(finding_pairs), len(set(finding_pairs)))
        for finding in result.ida:
            self.assertNotEqual(component_of[finding.p], component_of[finding.q])
            self.assert_ida_finding(automaton, finding)

    def assert_chain(self, automaton: Automaton, result) -> None:
        """The chain is ``degree`` of the reported findings, each starting at a state
        the previous one's ``q`` reaches."""
        self.assertEqual(len(result.chain), result.degree)
        for finding in result.chain:
            self.assertIn(finding, result.ida)
        reach = Oracle._reach(automaton, len(automaton.states))
        for first, second in zip(result.chain, result.chain[1:]):
            self.assertIn(second.p, reach[first.q])

    def assert_path(
        self, automaton: Automaton, path: Sequence[int], start: int, end: int
    ) -> None:
        table = label_table(automaton)
        self.assertGreaterEqual(len(path), 2)
        self.assertEqual(path[0], start)
        self.assertEqual(path[-1], end)
        for source, target in zip(path, path[1:]):
            self.assertIn((source, target), table)

    def assert_labels(self, automaton: Automaton, paths, labels) -> None:
        table = label_table(automaton)
        self.assertEqual(len(labels), len(paths[0]) - 1)
        for step, label in enumerate(labels):
            expected = CharSet.ANY
            for path in paths:
                expected = expected.intersect(table[(path[step], path[step + 1])])
            self.assertFalse(label.is_empty())
            self.assertEqual(label, expected)

    def assert_eda_finding(self, automaton: Automaton, finding) -> None:
        state = finding.state
        self.assert_path(automaton, finding.cycle_a, state, state)
        self.assert_path(automaton, finding.cycle_b, state, state)
        self.assertEqual(len(finding.cycle_a), len(finding.cycle_b))
        self.assertNotEqual(tuple(finding.cycle_a), tuple(finding.cycle_b))
        self.assert_labels(
            automaton, (finding.cycle_a, finding.cycle_b), finding.labels
        )
        # Reading the word k times, each round can follow either cycle, and different
        # choices give different paths: at least 2**k of them.
        word = word_of(finding.labels)
        for rounds in range(1, 5):
            self.assertGreaterEqual(
                count_paths(automaton, state, state, word * rounds), 2**rounds
            )

    def assert_ida_finding(self, automaton: Automaton, finding) -> None:
        p, q = finding.p, finding.q
        self.assertNotEqual(p, q)
        self.assert_path(automaton, finding.path_p, p, p)
        self.assert_path(automaton, finding.path_pq, p, q)
        self.assert_path(automaton, finding.path_q, q, q)
        self.assertEqual(len(finding.path_p), len(finding.path_pq))
        self.assertEqual(len(finding.path_q), len(finding.path_pq))
        self.assert_labels(
            automaton,
            (finding.path_p, finding.path_pq, finding.path_q),
            finding.labels,
        )
        # Reading the word k times, the crossing can happen in any of the k rounds,
        # and the state after each round tells the choices apart: at least k paths.
        word = word_of(finding.labels)
        for rounds in range(1, 6):
            self.assertGreaterEqual(
                count_paths(automaton, p, q, word * rounds), rounds
            )


# ---------------------------------------------------------------------------------
# The tests.


class TestNoCycles(AmbiguityAssertions):
    def test_single_state_without_transitions_is_finite(self):
        self.analyse_case(SINGLE_STATE)

    def test_straight_line_is_finite(self):
        self.analyse_case(STRAIGHT_LINE)

    def test_acyclic_diamond_is_finite_although_two_paths_exist(self):
        self.analyse_case(ACYCLIC_DIAMOND)


class TestFiniteWithCycles(AmbiguityAssertions):
    def test_self_loop_is_finite(self):
        self.analyse_case(SELF_LOOP)

    def test_deterministic_cycle_is_finite(self):
        self.analyse_case(DETERMINISTIC_CYCLE)

    def test_two_loops_that_never_rejoin_are_finite(self):
        self.analyse_case(TWO_LOOPS_NEVER_REJOIN)

    def test_two_loops_on_different_letters_are_finite(self):
        self.analyse_case(TWO_LOOPS_DIFFERENT_LETTERS)

    def test_two_ways_into_one_loop_are_finite(self):
        self.analyse_case(DIAMOND_INTO_LOOP)

    def test_fork_on_a_cycle_that_cannot_rejoin_is_finite(self):
        self.analyse_case(FORK_THAT_CANNOT_REJOIN)

    def test_branches_on_different_letters_are_finite(self):
        self.analyse_case(BRANCHES_ON_DIFFERENT_LETTERS)


class TestLabelsPreventIda(AmbiguityAssertions):
    def test_loops_on_different_letters_are_finite(self):
        self.analyse_case(LOOPS_ON_A_THEN_B)

    def test_crossing_on_the_first_loops_letter_is_finite(self):
        self.analyse_case(CROSSING_ON_A_INTO_B_LOOP)

    def test_crossing_label_outside_the_common_letter_is_finite(self):
        self.analyse_case(CROSSING_LABEL_DISJOINT_FROM_COMMON_LETTER)

    def test_crossing_out_of_phase_with_both_cycles_is_finite(self):
        self.analyse_case(OUT_OF_PHASE_CROSSING)


class TestPolynomial(AmbiguityAssertions):
    def test_two_chained_loops_have_degree_one(self):
        result = self.analyse_case(TWO_LOOPS_CHAINED)
        self.assertEqual(len(result.ida), 1)
        finding = result.ida[0]
        self.assertEqual((finding.p, finding.q), (0, 1))
        for label in finding.labels:
            self.assertEqual(label, CharSet.of("a"))

    def test_crossing_through_a_state_on_no_cycle(self):
        result = self.analyse_case(CROSSING_THROUGH_ACYCLIC_STATE)
        self.assertEqual([(f.p, f.q) for f in result.ida], [(0, 2)])
        # The crossing goes 0 -> 1 -> 2, so it takes at least two steps.
        self.assertGreaterEqual(len(result.ida[0].path_pq), 3)

    def test_finding_labels_are_the_letter_common_to_all_three_paths(self):
        result = self.analyse_case(CROSSING_ON_COMMON_LETTER)
        self.assertEqual(len(result.ida), 1)
        for label in result.ida[0].labels:
            self.assertEqual(label, CharSet.of("b"))

    def test_three_chained_loops_have_degree_two(self):
        result = self.analyse_case(THREE_LOOPS_CHAINED)
        self.assertEqual(
            sorted((f.p, f.q) for f in result.ida), [(0, 1), (0, 2), (1, 2)]
        )

    def test_four_chained_loops_have_degree_three(self):
        result = self.analyse_case(FOUR_LOOPS_CHAINED)
        self.assertEqual(
            sorted((f.p, f.q) for f in result.ida),
            [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)],
        )

    def test_components_with_several_states(self):
        self.analyse_case(TWO_CYCLES_CHAINED)

    def test_every_state_of_a_component_is_tried(self):
        self.analyse_case(CROSSING_FROM_THE_OTHER_PHASE)

    def test_witness_longer_than_either_cycle(self):
        result = self.analyse_case(CYCLES_OF_LENGTH_TWO_AND_THREE)
        # Lengths must be divisible by 2 (p's cycle) and 3 (q's): at least 6 steps.
        self.assertGreaterEqual(len(result.ida[0].labels), 6)

    def test_degree_follows_the_longest_branch_of_a_diamond(self):
        self.analyse_case(DIAMOND_OF_LOOPS)

    def test_degree_counts_only_ida_edges(self):
        result = self.analyse_case(DIAMOND_WITH_LABELS)
        self.assertEqual(
            sorted((f.p, f.q) for f in result.ida), [(0, 1), (0, 3), (1, 3)]
        )

    def test_retry_state_before_a_loop(self):
        self.analyse_case(RETRY_BEFORE_LOOP)

    def test_findings_linked_by_a_path_chain(self):
        result = self.analyse_case(TWO_FINDINGS_LINKED_BY_A_PATH)
        self.assertEqual(sorted((f.p, f.q) for f in result.ida), [(0, 1), (2, 3)])

    def test_findings_linked_through_an_acyclic_state_chain(self):
        self.analyse_case(TWO_FINDINGS_LINKED_THROUGH_AN_ACYCLIC_STATE)

    def test_a_crossing_from_any_state_of_a_component_is_found(self):
        self.analyse_case(CROSSING_FROM_THE_SECOND_STATE_OF_A_COMPONENT)

    def test_equal_chains_start_from_the_component_finished_first(self):
        self.analyse_case(TWO_SEPARATE_FINDINGS)

    def test_equal_findings_from_one_component_take_the_first_in_ida_order(self):
        result = self.analyse_case(ONE_LOOP_INTO_TWO)
        self.assertEqual([(f.p, f.q) for f in result.ida], [(0, 2), (0, 1)])

    def test_findings_that_cannot_reach_each_other_do_not_chain(self):
        result = self.analyse_case(TWO_FINDINGS_ON_SEPARATE_BRANCHES)
        self.assertEqual(sorted((f.p, f.q) for f in result.ida), [(1, 3), (2, 4)])


class TestPatternDegrees(unittest.TestCase):
    """The degree of automata built from patterns, in match mode. Each expected value
    counts the paths on a^n (or a^n b^n): a chain of d crossings, each free to happen
    at any of about n places, gives about n^d paths."""

    def degree_of(self, pattern: str) -> Optional[int]:
        built = build_automaton(build_program(parse(pattern, ""), analysis=True), "match")
        return analyse(built).degree

    def test_two_loops_on_one_letter(self):
        # a*a* on a^n: the split point has n + 1 places.
        self.assertEqual(self.degree_of("a*a*"), 1)

    def test_three_loops_on_one_letter(self):
        # a*a*a* on a^n: two split points, about n^2 / 2 paths.
        self.assertEqual(self.degree_of("a*a*a*"), 2)

    def test_two_pairs_of_loops_on_different_letters(self):
        # a*a*b*b* on a^n b^n: (n + 1)^2 paths. The reference matcher agrees: in
        # fullmatch mode on a^n b^n followed by "!" its steps grow towards n^3, as for
        # a*a*a*, and unlike the n^2 of a*a* (review of 19 December 2026).
        self.assertEqual(self.degree_of("a*a*b*b*"), 2)
        self.assertEqual(self.degree_of("a*a*xb*b*"), 2)


class TestExponential(AmbiguityAssertions):
    def assert_one_finding(self, case: Case) -> None:
        result = self.analyse_case(case)
        # Each automaton below has exactly one component with EDA, and section 5.3
        # allows at most one finding per component.
        self.assertEqual(len(result.eda), 1)

    def test_loop_beside_a_two_cycle(self):
        self.assert_one_finding(LOOP_AND_TWO_CYCLE)

    def test_two_copies_of_one_state(self):
        self.assert_one_finding(TWO_COPIES)

    def test_two_parallel_cycles(self):
        self.assert_one_finding(TWO_PARALLEL_CYCLES)

    def test_fork_that_rejoins_on_a_common_letter(self):
        self.assert_one_finding(FORK_THAT_REJOINS_ON_COMMON_LETTER)

    def test_diamond_on_a_cycle(self):
        self.assert_one_finding(DIAMOND_ON_CYCLE)

    def test_eda_after_a_prefix(self):
        self.assert_one_finding(EDA_AFTER_PREFIX)

    def test_eda_wins_over_ida(self):
        self.assert_one_finding(EDA_AFTER_IDA)


# ---------------------------------------------------------------------------------
# Budgets.

# A deterministic 10-cycle on a. The pair product from its diagonal nodes reaches only
# the 10 diagonal nodes, since each state has one transition. Finite: one path per word.
TEN_CYCLE = Case(tuple((i, "a", (i + 1) % 10) for i in range(10)), "finite")

# A deterministic 5-cycle P = 0..4 and 7-cycle Q = 5..11, both on [ab], joined by
# 4 -c-> 5. No EDA: each cycle is deterministic. No IDA: the first and third paths of a
# triple read [ab], so the second can never take the c crossing. Each of the 35 triple
# searches (p in P, q in Q) visits the 35 nodes (p + i, p + i, q + i), i < lcm(5, 7),
# with each index taken around its own cycle.
TWO_CYCLES_WITH_UNUSABLE_CROSSING = Case(
    tuple((i, "ab", (i + 1) % 5) for i in range(4))
    + ((4, "ab", 0), (4, "c", 5))
    + tuple((i, "ab", i + 1) for i in range(5, 11))
    + ((11, "ab", 5),),
    "finite",
)


@contextlib.contextmanager
def patched_limit(name: str, value: int) -> Iterator[None]:
    """Set limit ``name`` to ``value`` wherever the ambiguity module could read it: in
    ``sisyphus.limits``, and in ``sisyphus.ambiguity`` if it imported the name."""
    with contextlib.ExitStack() as stack:
        for module in (limits, ambiguity):
            if hasattr(module, name):
                stack.enter_context(mock.patch.object(module, name, value))
        yield


class TestBudget(AmbiguityAssertions):
    def assert_budget_exceeded(self, case: Case, name: str, maximum: int) -> None:
        with patched_limit(name, maximum):
            with self.assertRaises(AnalysisBudgetExceeded) as caught:
                analyse(case.automaton())
        err = caught.exception
        self.assertIsInstance(err, SisyphusError)
        self.assertEqual(err.limit, limits.LIMIT_NAMES[name])
        self.assertEqual(err.maximum, maximum)
        self.assertGreater(err.value, maximum)

    def test_cases_are_finite_within_the_default_budgets(self):
        # Without this, the tests below could pass on an analysis that raises anyway.
        self.analyse_case(TEN_CYCLE)
        self.analyse_case(TWO_CYCLES_WITH_UNUSABLE_CROSSING)

    def test_pair_product_over_budget_raises_instead_of_finite(self):
        self.assert_budget_exceeded(TEN_CYCLE, "MAX_PAIR_NODES", 5)

    def test_pair_product_one_node_over_budget_raises(self):
        # 10 pair nodes are explored (see TEN_CYCLE); a budget of 9 is exceeded.
        self.assert_budget_exceeded(TEN_CYCLE, "MAX_PAIR_NODES", 9)

    def test_pair_product_exactly_at_budget_completes(self):
        # Section 5.3 raises on exceeding the budget in explored product nodes, and
        # the product from TEN_CYCLE's diagonal has exactly 10 distinct nodes.
        with patched_limit("MAX_PAIR_NODES", 10):
            self.analyse_case(TEN_CYCLE)

    def test_product_steps_exactly_at_budget_complete(self):
        # TEN_CYCLE: each of the 10 diagonal pair nodes has one combination of
        # transitions, so one intersection each. With one component there is no IDA
        # search. 10 steps in all.
        with patched_limit("MAX_PRODUCT_STEPS", 10):
            self.analyse_case(TEN_CYCLE)

    def test_product_steps_one_over_budget_raise(self):
        self.assert_budget_exceeded(TEN_CYCLE, "MAX_PRODUCT_STEPS", 9)

    def test_exact_counts_on_a_crossing_into_another_loop(self):
        # CROSSING_ON_A_INTO_B_LOOP: 0 -a-> 0, 0 -a-> 1, 1 -b-> 1. Components {1}, {0}.
        # Pair product: one node per component, (1, 1) and (0, 0); 0 -a-> 1 leaves
        # {0}, so it makes no pair. One intersection each: 2 steps.
        # Triple product, 0 to 1: the start node (0, 0, 1) only. 0 reads a, 1 reads b:
        # the check of what the three states read takes 2 intersections and finds
        # nothing in common. 4 steps in all.
        case = CROSSING_ON_A_INTO_B_LOOP
        with patched_limit("MAX_PAIR_NODES", 2), patched_limit(
            "MAX_TRIPLE_NODES", 1
        ), patched_limit("MAX_PRODUCT_STEPS", 4):
            self.analyse_case(case)
        self.assert_budget_exceeded(case, "MAX_PAIR_NODES", 1)
        self.assert_budget_exceeded(case, "MAX_TRIPLE_NODES", 0)
        self.assert_budget_exceeded(case, "MAX_PRODUCT_STEPS", 3)

    def test_components_that_cannot_reach_each_other_are_not_searched(self):
        # TWO_SEPARATE_FINDINGS: two triple searches, {0} to {2} and {1} to {3}, each
        # visiting its start (p, p, q) and then its goal (p, q, q): 4 nodes. Searching
        # {0} to {3} or {1} to {2} as well would visit more.
        with patched_limit("MAX_TRIPLE_NODES", 4):
            self.analyse_case(TWO_SEPARATE_FINDINGS)
        self.assert_budget_exceeded(TWO_SEPARATE_FINDINGS, "MAX_TRIPLE_NODES", 3)

    def test_character_set_work_on_a_crossing_into_another_loop(self):
        # CROSSING_ON_A_INTO_B_LOOP, one interval per label, each label its own object.
        # What each state reads: 0 has two labels, both [a]; the second is equal to the
        # first but another object, so meeting it costs its interval (1) and they merge
        # with no union. 1 reads [b]. Pair product: [b] & [b] (2), [a] & [a] (2).
        # Triple product: [a] & [b] (2), empty, then that & [a] (0 + 1). 8 in all.
        case = CROSSING_ON_A_INTO_B_LOOP
        with patched_limit("MAX_CHARSET_WORK", 8):
            self.analyse_case(case)
        self.assert_budget_exceeded(case, "MAX_CHARSET_WORK", 7)

    def test_off_diagonal_pair_nodes_check_what_their_states_read(self):
        # FORK_THAT_CANNOT_REJOIN: 0 -a-> 1, 0 -a-> 2, 1 -b-> 0, 2 -c-> 0, one
        # component, so no IDA search. Steps: (0, 0) tries 2 x 2 combinations (4),
        # reaching (1, 1), (1, 2), (2, 1) and (2, 2). (1, 1) and (2, 2) try one each
        # (2). (1, 2) and (2, 1) check what their states read, [b] against [c], one
        # step each and nothing in common (2). 8 steps.
        # Set work: the second [a] label meets the first (1). [a] & [a] (2), the
        # other three combinations then remembered (0). [b] & [b] (2), [c] & [c] (2),
        # [b] & [c] (2), [c] & [b] (2). 11.
        case = FORK_THAT_CANNOT_REJOIN
        with patched_limit("MAX_PRODUCT_STEPS", 8), patched_limit("MAX_CHARSET_WORK", 11):
            self.analyse_case(case)
        self.assert_budget_exceeded(case, "MAX_PRODUCT_STEPS", 7)
        self.assert_budget_exceeded(case, "MAX_CHARSET_WORK", 10)

    def test_union_of_what_a_state_reads_is_charged(self):
        # LOOPS_ON_A_THEN_B: 0 -a-> 0, 0 -b-> 1, 1 -b-> 1. Components {1}, {0}.
        # What each state reads: [a] | [b] (2) for 0; for 1, its [b] label meets the
        # equal [b] of 0 -b-> 1 (1). Pair product: [b] & [b] (2), [a] & [a] (2).
        # Triple from (0, 0, 1): [a-b] & [b] (2), then [b] & [a-b] (2); then the one
        # combination of the first and third paths, [a] & [b] (2), empty. 13.
        # Steps: 1 + 1 for the pair nodes, 2 for the check, 1 combination: 5.
        case = LOOPS_ON_A_THEN_B
        with patched_limit("MAX_CHARSET_WORK", 13), patched_limit("MAX_PRODUCT_STEPS", 5):
            self.analyse_case(case)
        self.assert_budget_exceeded(case, "MAX_CHARSET_WORK", 12)
        self.assert_budget_exceeded(case, "MAX_PRODUCT_STEPS", 4)

    def test_middle_moves_are_listed_one_step_per_transition(self):
        # 0 -a-> 0, 0 -a-> 1, 1 -a-> 1, 0 -b-> 2. Components {1}, {2}, {0}; {2} has no
        # cycle. Pair product: (1, 1) and (0, 0), one combination each (2). Triple
        # from (0, 0, 1): what the states read, [a-b] & [a] then [a] & [a-b] (2); the
        # first and third paths, [a] & [a] (1); the middle path from 0 looks at its
        # three transitions (3) and keeps 0 -> 0 and 0 -> 1, since {2} cannot reach
        # {1}; each is tried (2), and (0, 1, 1) is the goal. 10 steps.
        case = MIDDLE_PATH_WITH_A_DEAD_END
        with patched_limit("MAX_PRODUCT_STEPS", 10):
            self.analyse_case(case)
        self.assert_budget_exceeded(case, "MAX_PRODUCT_STEPS", 9)

    def test_transitions_that_leave_the_searched_components_cost_nothing(self):
        # Regression from the second M3 review: a b separates (?:aa)* from a loop of
        # 251 a's, and the last state of that loop has 1,990 more exits to single
        # characters. The searches ignore transitions leaving their components, but
        # walked past every one of them without counting it: 2 minutes, every
        # budget unspent. Only one word, a^n, can loop in both, and only after the b,
        # so the answer is finite. The searches now see only the transitions that can
        # take part, so this costs what the same pattern without the exits costs.
        pattern = (
            "(?:aa)*(?:b(?:" + "a" * 251 + ")*"
            + "".join("|" + chr(0x1000 + k) for k in range(1990)) + ")"
        )
        built = build_automaton(build_program(parse(pattern, ""), analysis=True), "match")
        self.assertEqual(analyse(built).kind, "finite")

    def test_many_large_classes_stop_on_character_set_work(self):
        # Regression from the second M3 review: two cycles, of 101 and 99 classes, each
        # class \w without one CJK character, all different. Each pair node intersects
        # two new 771-interval sets, and every result was remembered: 2.3 GB.
        first = "".join("[^\\W%s]" % chr(0x4E00 + i) for i in range(101))
        second = "".join("[^\\W%s]" % chr(0x4E00 + 101 + i) for i in range(99))
        built = build_automaton(
            build_program(parse("(?:%s|%s)*" % (first, second), ""), analysis=True),
            "match",
        )
        with self.assertRaises(AnalysisBudgetExceeded) as caught:
            analyse(built)
        self.assertEqual(caught.exception.limit, "character set work")

    def test_wide_disjoint_loops_finish_within_the_budgets(self):
        # Regression from the M3 review: 40 alternatives in each of two loops on
        # disjoint letters took 110 s while visiting few product nodes, because the
        # work per node was not counted. No word loops in both, so it is finite.
        first = "|".join(chr(0x100 + i) for i in range(40))
        second = "|".join(chr(0x400 + i) for i in range(40))
        built = build_automaton(
            build_program(parse("(?:%s)*(?:%s)*" % (first, second), ""), analysis=True),
            "match",
        )
        self.assertEqual(analyse(built).kind, "finite")

    def test_triple_product_over_budget_raises_instead_of_finite(self):
        # Every triple search visits 35 nodes, so 10 is exceeded whether the budget
        # counts one search or all of them.
        self.assert_budget_exceeded(
            TWO_CYCLES_WITH_UNUSABLE_CROSSING, "MAX_TRIPLE_NODES", 10
        )


# ---------------------------------------------------------------------------------
# The oracle and the cross-check.


# Every hand-worked case above, by name, for the oracle's own test.
HAND_CASES = {
    name: value for name, value in sorted(globals().items()) if isinstance(value, Case)
}


class TestOracle(unittest.TestCase):
    """The oracle reproduces every hand-worked answer, so a disagreement in the
    cross-check below points at the analysis, not at the oracle."""

    def test_oracle_agrees_with_every_hand_worked_case(self):
        for name, case in HAND_CASES.items():
            with self.subTest(case=name):
                decided = ORACLE.decide(case.automaton())
                self.assertIsNotNone(decided)
                self.assertEqual(decided.kind, case.kind)
                self.assertEqual(decided.degree, case.degree)

    def test_oracle_finds_the_ida_pairs_of_the_labelled_diamond(self):
        decided = ORACLE.decide(DIAMOND_WITH_LABELS.automaton())
        pairs = sorted(
            (min(first), min(second))
            for first, second in decided.ida_component_pairs
        )
        self.assertEqual(pairs, [(0, 1), (0, 3), (1, 3)])


DEFAULT_RANDOM_AUTOMATA = 600


def random_automata(seed: int, count: int) -> List[Automaton]:
    """Random automata of 2 to 5 states over {a, b}, at most one transition per
    ordered pair of states, unreachable states dropped."""
    rng = random.Random(seed)
    result = []
    for _ in range(count):
        state_count = rng.randint(2, 5)
        density = rng.choice((0.25, 0.35, 0.5))
        edges = [
            (source, rng.choice(("a", "b", "ab")), target)
            for source in range(state_count)
            for target in range(state_count)
            if rng.random() < density
        ]
        edges = renumbered(edges, state_count)
        reached = 1 + max([0] + [target for _, _, target in edges])
        result.append(build(edges, state_count=reached))
    return result


class TestCrossCheck(AmbiguityAssertions):
    """docs/06-test-plan.md section 4.5: on small automata, the class, the degree and
    the IDA component pairs agree with the oracle, and every finding pumps."""

    def test_random_automata_agree_with_the_oracle(self):
        count = support.fuzz_count(DEFAULT_RANDOM_AUTOMATA)
        automata = random_automata(support.FUZZ_SEED + 41, count)
        kinds_seen = set()
        for number, automaton in enumerate(automata):
            decided = ORACLE.decide(automaton)
            if decided is None:
                continue
            with self.subTest(automaton=number, transitions=automaton.transitions):
                result = analyse(automaton)
                self.assertEqual(result.kind, decided.kind)
                self.assertEqual(result.degree, decided.degree)
                self.assert_consistent(automaton, result)
                if result.kind == "polynomial":
                    component_of = {
                        state: c for c in decided.components for state in c
                    }
                    self.assertEqual(
                        {
                            (component_of[f.p], component_of[f.q])
                            for f in result.ida
                        },
                        set(decided.ida_component_pairs),
                    )
                self.assertEqual(analyse(automaton), result)
            kinds_seen.add(decided.kind)
        if count >= DEFAULT_RANDOM_AUTOMATA:
            # The sample is only a test if it holds all three classes.
            self.assertEqual(kinds_seen, set(KINDS))


if __name__ == "__main__":
    unittest.main()
