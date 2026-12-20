"""Ambiguity finding -> candidate attack strings: prefix, pump, suffix.

Invariant: a candidate is only a candidate. Nothing here decides that a pattern is
vulnerable; ``measure`` runs each candidate on the reference matcher and only measured
growth counts (docs/04-theory.md section 8). What this module guarantees is narrower:
the pump reads the finding's ambiguous loop, the prefix leads to it, and a candidate
marked ``total_failure`` has a suffix after which no path of T can accept once enough
pumps came before for the configurations to cycle. That holds because the suffix is
found from the union of the configurations in the cycle, and a larger configuration can
only accept more. After fewer pumps the string may still match.

The searches are breadth-first, try one character per atom (``alphabet``), and charge
their work to ``MAX_SET_SEARCH_STEPS``. The construction is docs/05-architecture.md
section 5.4.
"""

from __future__ import annotations

from collections import deque
from typing import Deque, Dict, FrozenSet, List, NamedTuple, Optional, Sequence, Set, Tuple, Union

from sisyphus import limits
from sisyphus.ambiguity import Ambiguity, EdaFinding, IdaFinding
from sisyphus.automaton import Automaton
from sisyphus.budget import Budget
from sisyphus.charset import CharSet

Finding = Union[EdaFinding, IdaFinding]


class Candidate(NamedTuple):
    prefix: str
    pump: str
    suffix: str
    finding: Finding
    total_failure: bool


class _Config(NamedTuple):
    """The states the paths are in; as a bit mask over atoms, the characters that would
    let an accept fire if read next; whether ending the string here would let one."""

    states: FrozenSet[int]
    pending: int
    pending_end: bool


def candidates(
    automaton: Automaton, ambiguity: Ambiguity, atoms: Sequence[CharSet]
) -> Tuple[Candidate, ...]:
    """Candidates for every finding of ``ambiguity``, in the order of section 5.4, at
    most ``MAX_CANDIDATES``. Raises ``AnalysisBudgetExceeded`` past
    ``MAX_SET_SEARCH_STEPS``."""
    search = _Search(automaton, atoms, Budget("MAX_SET_SEARCH_STEPS"))
    findings: List[Finding] = list(ambiguity.eda) + list(ambiguity.ida)
    findings.sort(key=lambda finding: len(finding.labels))
    found: List[Candidate] = []
    seen: Set[Tuple[str, str, str]] = set()
    for finding in findings:
        samples = [label.sample() for label in finding.labels]
        if any(sample is None for sample in samples):
            continue
        pump = "".join(chr(sample) for sample in samples)
        if isinstance(finding, EdaFinding):
            pivot = finding.state
            pumped = frozenset(finding.cycle_a + finding.cycle_b)
        else:
            pivot = finding.p
            pumped = frozenset(finding.path_p + finding.path_pq + finding.path_q)
        prefix = search.prefix(pivot)
        if prefix is None:
            continue
        suffix = search.suffix(prefix, pump, None)
        if suffix is not None:
            options = [(suffix, True)]
        else:
            options = []
            restricted = search.suffix(prefix, pump, pumped)
            if restricted is not None:
                options.append((restricted, False))
            # A pattern that always matches in the end, such as a*a*$ in search mode,
            # can still be slow on the way: one wrong character is often enough.
            options.extend((chr(sample), False) for sample in search.samples)
            options.append(("", False))
        for suffix, total_failure in options:
            key = (prefix, pump, suffix)
            if key in seen:
                continue
            seen.add(key)
            found.append(Candidate(prefix, pump, suffix, finding, total_failure))
            if len(found) == limits.MAX_CANDIDATES:
                return tuple(found)
    return tuple(found)


def blocked_candidates(
    automaton: Automaton, ambiguity: Ambiguity, atoms: Sequence[CharSet]
) -> Tuple[Candidate, ...]:
    """Search mode only, tried after ``candidates`` found no witness (open question
    T15): another branch can match at position 0 and end the search before the pump
    is read, as ``^a+`` does in ``^a+|a+$``. One leading character that branch cannot
    start with blocks it, and the search reaches the pivot after a retry.

    Unlike ``candidates``, the prefix does not reach the pivot along a path from the
    start, so nothing is claimed about the whole match: ``total_failure`` is False and
    the suffixes are one character per atom, then the empty string."""
    search = _Search(automaton, atoms, Budget("MAX_SET_SEARCH_STEPS"))
    findings: List[Finding] = list(ambiguity.eda) + list(ambiguity.ida)
    findings.sort(key=lambda finding: len(finding.labels))
    found: List[Candidate] = []
    seen: Set[Tuple[str, str, str]] = set()
    endings = [chr(sample) for sample in search.samples] + [""]
    for finding in findings:
        samples = [label.sample() for label in finding.labels]
        if any(sample is None for sample in samples):
            continue
        pump = "".join(chr(sample) for sample in samples)
        pivot = finding.state if isinstance(finding, EdaFinding) else finding.p
        route = search.prefix(pivot)
        if route is None:
            continue
        for lead in search.samples:
            for suffix in endings:
                key = (chr(lead) + route, pump, suffix)
                if key in seen:
                    continue
                seen.add(key)
                found.append(Candidate(key[0], pump, suffix, finding, False))
                if len(found) == limits.MAX_CANDIDATES:
                    return tuple(found)
    return tuple(found)


class _Search:
    def __init__(self, automaton: Automaton, atoms: Sequence[CharSet], steps: Budget) -> None:
        self._automaton = automaton
        self._steps = steps
        self.samples = [atom.sample() for atom in atoms]
        # Set -> mask of the atoms inside it, by identity: T reuses a few sets often.
        self._masks: Dict[int, int] = {}
        self._kept: List[CharSet] = []

    def _mask(self, charset: CharSet) -> int:
        """Atoms are inside or outside every set of T, so one member decides."""
        mask = self._masks.get(id(charset))
        if mask is None:
            # Not charged: one pass per distinct set of T, each over at most
            # MAX_ALPHABET_ATOMS samples, both already bounded.
            mask = 0
            for index, sample in enumerate(self.samples):
                if charset.contains(sample):
                    mask |= 1 << index
            self._masks[id(charset)] = mask
            self._kept.append(charset)
        return mask

    def _accepts_anywhere(self, state: int) -> bool:
        return any(
            accept.at_end and accept.next_chars == CharSet.ANY
            for accept in self._automaton.accepts[state]
        )

    def prefix(self, pivot: int) -> Optional[str]:
        """The shortest string taking a path from the start to ``pivot``, avoiding
        accepts-anywhere states on the way if it can."""
        found = self._shortest_route(pivot, avoid=True)
        if found is None:
            found = self._shortest_route(pivot, avoid=False)
        return found

    def _shortest_route(self, pivot: int, avoid: bool) -> Optional[str]:
        automaton = self._automaton

        def usable(state: int) -> bool:
            return state == pivot or not (avoid and self._accepts_anywhere(state))

        parent: Dict[int, Tuple[Optional[int], str]] = {}
        waiting: Deque[int] = deque()
        for state in automaton.initial:
            if state not in parent and usable(state):
                parent[state] = (None, "")
                waiting.append(state)
        while waiting and pivot not in parent:
            state = waiting.popleft()
            for transition in automaton.transitions[state]:
                self._steps.spend()
                target = transition.target
                if target in parent or not usable(target):
                    continue
                parent[target] = (state, chr(transition.label.sample()))
                waiting.append(target)
        if pivot not in parent:
            return None
        characters: List[str] = []
        state: Optional[int] = pivot
        while state is not None:
            before, character = parent[state]
            characters.append(character)
            state = before
        return "".join(reversed(characters))

    def _read(
        self, config: _Config, code_point: int, allowed: Optional[FrozenSet[int]]
    ) -> _Config:
        """The configuration after reading ``code_point``; with ``allowed``, only those
        states and their accepts are followed."""
        automaton = self._automaton
        self._steps.spend(
            1
            + sum(
                len(automaton.transitions[state]) + len(automaton.accepts[state])
                for state in config.states
            )
        )
        states: Set[int] = set()
        pending = 0
        pending_end = False
        for state in config.states:
            for transition in automaton.transitions[state]:
                if transition.label.contains(code_point) and (
                    allowed is None or transition.target in allowed
                ):
                    states.add(transition.target)
            for accept in automaton.accepts[state]:
                if accept.label.contains(code_point):
                    pending |= self._mask(accept.next_chars)
                    pending_end = pending_end or accept.at_end
        return _Config(frozenset(states), pending, pending_end)

    def _pumped(
        self, prefix: str, pump: str, allowed: Optional[FrozenSet[int]]
    ) -> _Config:
        """The union of the configurations after each whole pump, once they cycle."""
        automaton = self._automaton
        pending = 0
        for accept in automaton.initial_accepts:
            pending |= self._mask(accept.next_chars)
        config = _Config(
            frozenset(automaton.initial),
            pending,
            any(accept.at_end for accept in automaton.initial_accepts),
        )
        for character in prefix:
            config = self._read(config, ord(character), None)
        if allowed is not None:
            config = _Config(config.states & allowed, 0, False)
        after_pumps: Dict[_Config, int] = {}
        cycle: List[_Config] = []
        while config not in after_pumps:
            after_pumps[config] = len(after_pumps)
            cycle.append(config)
            for character in pump:
                config = self._read(config, ord(character), allowed)
        # Every configuration from the first repeated one on recurs after ever more
        # pumps, so the union covers any large number of them.
        repeating = cycle[after_pumps[config]:]
        states: Set[int] = set()
        pending = 0
        pending_end = False
        for member in repeating:
            states |= member.states
            pending |= member.pending
            pending_end = pending_end or member.pending_end
        return _Config(frozenset(states), pending, pending_end)

    def suffix(
        self, prefix: str, pump: str, allowed: Optional[FrozenSet[int]]
    ) -> Optional[str]:
        """The shortest suffix after which nothing accepts, or None."""
        start = self._pumped(prefix, pump, allowed)
        if not start.pending_end:
            return ""
        parent: Dict[_Config, Tuple[Optional[_Config], str]] = {start: (None, "")}
        waiting: Deque[_Config] = deque([start])
        while waiting:
            config = waiting.popleft()
            for index, sample in enumerate(self.samples):
                if config.pending >> index & 1:
                    continue
                following = self._read(config, sample, allowed)
                if following in parent:
                    continue
                parent[following] = (config, chr(sample))
                if not following.pending_end:
                    return self._spell(parent, following)
                waiting.append(following)
        return None

    @staticmethod
    def _spell(parent: Dict[_Config, Tuple[Optional[_Config], str]], end: _Config) -> str:
        characters: List[str] = []
        config: Optional[_Config] = end
        while config is not None:
            before, character = parent[config]
            characters.append(character)
            config = before
        return "".join(reversed(characters))
