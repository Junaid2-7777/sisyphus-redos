"""Finitely ambiguous automaton T -> the most paths it has on any one string.

Invariant: ``most_paths`` returns a number only if it is the exact maximum, over every
string, of the paths of T labelled by that string, and returns None only if some string
has more than ``cap`` paths. ``verdict`` calls ``LINEAR`` only below the cap: no IDA
proves the count is bounded ([WS91], docs/04-theory.md section 6), and this module says
how large the bound is, which the theorem does not (open question T7).

A count vector maps each state to the number of paths ending there. Reading a character
adds each state's count to every target of a transition that reads it. With one
character per atom, a breadth-first search over the distinct vectors reachable from the
start sees every vector any string reaches, because characters of one atom move a
vector the same way. Finite ambiguity bounds every entry, so there are finitely many
vectors and the search ends; ``MAX_SET_SEARCH_STEPS`` bounds how long it may take.
"""

from __future__ import annotations

from collections import deque
from typing import Deque, Dict, Optional, Sequence, Set, Tuple

from sisyphus.automaton import Automaton
from sisyphus.budget import Budget
from sisyphus.charset import CharSet

# A count vector as (state, count) pairs sorted by state, with no zero counts.
Vector = Tuple[Tuple[int, int], ...]


def most_paths(automaton: Automaton, atoms: Sequence[CharSet], cap: int) -> Optional[int]:
    """The most paths of ``automaton`` on any string, or None if a string has more than
    ``cap``. Raises ``AnalysisBudgetExceeded`` past ``MAX_SET_SEARCH_STEPS``: one step
    per vector expanded on one atom, plus one per transition of its states."""
    steps = Budget("MAX_SET_SEARCH_STEPS")
    samples = [atom.sample() for atom in atoms]
    counts: Dict[int, int] = {}
    for state in automaton.initial:
        counts[state] = counts.get(state, 0) + 1
    start = _vector(counts)
    most = sum(counts.values())
    if most > cap:
        return None
    seen: Set[Vector] = {start}
    waiting: Deque[Vector] = deque([start])
    while waiting:
        vector = waiting.popleft()
        for code_point in samples:
            steps.spend(1 + sum(len(automaton.transitions[state]) for state, _ in vector))
            following: Dict[int, int] = {}
            for state, count in vector:
                for transition in automaton.transitions[state]:
                    if transition.label.contains(code_point):
                        following[transition.target] = (
                            following.get(transition.target, 0) + count
                        )
            if not following:
                continue
            total = sum(following.values())
            if total > cap:
                return None
            most = max(most, total)
            reached = _vector(following)
            if reached not in seen:
                seen.add(reached)
                waiting.append(reached)
    return most


def _vector(counts: Dict[int, int]) -> Vector:
    return tuple(sorted(counts.items()))
