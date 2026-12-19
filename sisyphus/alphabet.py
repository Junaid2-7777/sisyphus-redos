"""Automaton T -> its atoms: the classes of characters that T cannot tell apart.

Invariant: every character set in T (state sets, transition labels, accept labels and
the sets of characters an accept needs next) either contains an atom or is disjoint
from it, and the atoms partition every code point. So a search over strings that tries
one character per atom tries every way T can react to a character, and nothing it
finds depends on which member of an atom it picked.

The construction is docs/05-architecture.md section 5.4: start from one atom holding
every character and split each atom by each set of T in turn. Its set operations are
charged to ``MAX_CHARSET_WORK``, and more than ``MAX_ALPHABET_ATOMS`` atoms raises
``AnalysisBudgetExceeded``, because every later search tries each atom at each step.
"""

from __future__ import annotations

from typing import Dict, List, Tuple

from sisyphus import limits
from sisyphus.automaton import Automaton
from sisyphus.budget import Budget
from sisyphus.charset import CharSet, SetOperations
from sisyphus.errors import AnalysisBudgetExceeded


def atoms(automaton: Automaton) -> Tuple[CharSet, ...]:
    """The atoms of ``automaton``, sorted by smallest code point."""
    operations = SetOperations(Budget("MAX_CHARSET_WORK"))
    parts: List[CharSet] = [CharSet.ANY]
    for charset in _sets_of(automaton, operations):
        # Negating walks the set's intervals once, so it is charged like an operand.
        operations.work.spend(len(charset.intervals))
        outside = charset.negate()
        refined: List[CharSet] = []
        for part in parts:
            for piece in (operations.intersect(part, charset), operations.intersect(part, outside)):
                if not piece.is_empty():
                    refined.append(piece)
        if len(refined) > limits.MAX_ALPHABET_ATOMS:
            raise AnalysisBudgetExceeded(
                limits.LIMIT_NAMES["MAX_ALPHABET_ATOMS"],
                len(refined),
                limits.MAX_ALPHABET_ATOMS,
            )
        parts = refined
    return tuple(sorted(parts, key=lambda part: part.intervals[0][0]))


def _sets_of(automaton: Automaton, operations: SetOperations) -> List[CharSet]:
    """Each distinct set of ``automaton`` once, in the order first met: states, then
    transitions, then accepts, each in index order, then the initial accepts."""
    found: Dict[int, CharSet] = {}

    def meet(charset: CharSet) -> None:
        known = operations.canonical(charset)
        found.setdefault(id(known), known)

    for state in automaton.states:
        meet(state.charset)
    for transitions in automaton.transitions:
        for transition in transitions:
            meet(transition.label)
    for accepts in automaton.accepts:
        for accept in accepts:
            if accept.label is not None:
                meet(accept.label)
            meet(accept.next_chars)
    # The witness search starts from these next_chars; an atom straddling one would
    # make its one-character-per-atom search misjudge the first character.
    for accept in automaton.initial_accepts:
        meet(accept.next_chars)
    return list(found.values())
