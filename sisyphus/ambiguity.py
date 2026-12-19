"""Automaton T -> its degree of ambiguity, with the evidence for it.

Invariant: the kind is "finite" only if T has no IDA, which by [WS91] bounds the number
of paths of T on every string by a constant, and so bounds the matcher's work by a
linear function of the input (docs/04-theory.md section 6). A search that runs out of
budget raises ``AnalysisBudgetExceeded``; it never ends in "finite". "polynomial" and
"exponential" are structural findings only: a verdict that a pattern is vulnerable is
reached by measuring, never from this module (docs/04-theory.md section 7).

The tests are the product-graph searches of docs/04-theory.md section 5.1, specified in
docs/05-architecture.md section 5.3. Every graph algorithm here is iterative.

T must have at most one transition from a state to any one target. ``build_automaton``
guarantees it: two ε-paths to the same place take different copies.
"""

from __future__ import annotations

from collections import deque
from typing import Callable, Dict, Hashable, List, NamedTuple, Optional, Sequence, Set, Tuple

from sisyphus import limits
from sisyphus.automaton import Automaton
from sisyphus.charset import CharSet, Intersections
from sisyphus.errors import AnalysisBudgetExceeded

FINITE = "finite"
POLYNOMIAL = "polynomial"
EXPONENTIAL = "exponential"


class EdaFinding(NamedTuple):
    """Two different cycles from ``state`` back to itself on the same string: each
    step of the string is a character in the matching entry of ``labels``."""

    state: int
    cycle_a: Tuple[int, ...]
    cycle_b: Tuple[int, ...]
    labels: Tuple[CharSet, ...]


class IdaFinding(NamedTuple):
    """Paths ``p`` to ``p``, ``p`` to ``q`` and ``q`` to ``q`` on the same string."""

    p: int
    q: int
    path_p: Tuple[int, ...]
    path_pq: Tuple[int, ...]
    path_q: Tuple[int, ...]
    labels: Tuple[CharSet, ...]


class Ambiguity(NamedTuple):
    kind: str
    # For "polynomial": the most IDA findings that can follow one another.
    degree: Optional[int]
    eda: Tuple[EdaFinding, ...]
    ida: Tuple[IdaFinding, ...]
    # For "polynomial": such a sequence of findings, first to last. Each starts at a
    # state the previous one's q reaches.
    chain: Tuple[IdaFinding, ...]


def analyse(automaton: Automaton) -> Ambiguity:
    """Classify ``automaton``. Raises ``AnalysisBudgetExceeded`` past
    ``MAX_PAIR_NODES`` or ``MAX_TRIPLE_NODES`` explored product nodes."""
    edges = _edges(automaton)
    state_count = len(automaton.states)
    components = _strongly_connected(
        range(state_count), lambda state: [target for target, _ in edges[state]]
    )
    component_of = [0] * state_count
    for index, members in enumerate(components):
        for state in members:
            component_of[state] = index
    cyclic = [
        any(component_of[target] == index for state in members for target, _ in edges[state])
        for index, members in enumerate(components)
    ]
    if not any(cyclic):
        return Ambiguity(FINITE, None, (), (), ())

    intersect = _CountedIntersections(
        Intersections(), _Budget("MAX_PRODUCT_STEPS", limits.MAX_PRODUCT_STEPS)
    )
    reads = _reads(edges)
    eda = _find_eda(edges, components, component_of, cyclic, intersect, reads)
    if eda:
        return Ambiguity(EXPONENTIAL, None, tuple(eda), (), ())

    ida = _find_ida(edges, components, component_of, cyclic, intersect, reads)
    if not ida:
        return Ambiguity(FINITE, None, (), (), ())
    chain = _longest_chain(ida, edges, components, component_of)
    return Ambiguity(POLYNOMIAL, len(chain), (), tuple(ida), chain)


Edges = List[List[Tuple[int, CharSet]]]


def _reads(edges: Edges) -> List[CharSet]:
    """Per state, every character some transition out of it reads. Product nodes
    whose states read no character in common have no edges, and this finds them with
    one intersection instead of one per combination of transitions."""
    reads = []
    for transitions in edges:
        union = CharSet()
        for _, label in transitions:
            union = union.union(label)
        reads.append(union)
    return reads


def _edges(automaton: Automaton) -> Edges:
    edges: Edges = []
    for state, transitions in enumerate(automaton.transitions):
        targets = [transition.target for transition in transitions]
        if len(set(targets)) != len(targets):
            raise ValueError("state %d has two transitions to one target" % state)
        edges.append([(transition.target, transition.label) for transition in transitions])
    return edges


def _strongly_connected(
    roots: Sequence[Hashable], successors: Callable[[Hashable], Sequence[Hashable]]
) -> List[List[Hashable]]:
    """Tarjan's algorithm with an explicit stack. Components come out in reverse
    topological order: every edge between two of them points to an earlier one."""
    index_of: Dict[Hashable, int] = {}
    low: Dict[Hashable, int] = {}
    on_stack: Set[Hashable] = set()
    stack: List[Hashable] = []
    components: List[List[Hashable]] = []
    for root in roots:
        if root in index_of:
            continue
        # (node, its successors, how many of them are done)
        work: List[list] = [[root, successors(root), 0]]
        index_of[root] = low[root] = len(index_of)
        stack.append(root)
        on_stack.add(root)
        while work:
            frame = work[-1]
            node, following, done = frame
            if done < len(following):
                frame[2] += 1
                child = following[done]
                if child not in index_of:
                    index_of[child] = low[child] = len(index_of)
                    stack.append(child)
                    on_stack.add(child)
                    work.append([child, successors(child), 0])
                elif child in on_stack:
                    low[node] = min(low[node], index_of[child])
                continue
            work.pop()
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index_of[node]:
                members: List[Hashable] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    members.append(member)
                    if member == node:
                        break
                components.append(members)
    return components


class _CountedIntersections:
    """Intersection that spends one step of a budget per call: the work of a product
    search is in these, whatever the number of nodes it visits."""

    def __init__(self, intersect: Intersections, budget: _Budget) -> None:
        self._intersect = intersect
        self._budget = budget

    def __call__(self, first: CharSet, second: CharSet) -> CharSet:
        self._budget.spend()
        return self._intersect(first, second)


class _Budget:
    def __init__(self, name: str, maximum: int) -> None:
        self.name = name
        self.maximum = maximum
        self.used = 0

    def spend(self) -> None:
        self.used += 1
        if self.used > self.maximum:
            raise AnalysisBudgetExceeded(
                limits.LIMIT_NAMES[self.name], self.used, self.maximum
            )


def _find_eda(
    edges: Edges,
    components: List[List[int]],
    component_of: List[int],
    cyclic: List[bool],
    intersect: _CountedIntersections,
    reads: List[CharSet],
) -> List[EdaFinding]:
    """Per component of T: does the pair product, restricted to the component and
    grown from its diagonal, have a strongly connected part holding both a diagonal
    and an off-diagonal node? Then two paths leave a state together, separate, and
    return to it on the same string."""
    budget = _Budget("MAX_PAIR_NODES", limits.MAX_PAIR_NODES)
    findings: List[EdaFinding] = []
    for index, members in enumerate(components):
        if not cyclic[index]:
            continue
        # Pair -> [(next pair, common label)]: memoised, since Tarjan and the cycle
        # search below both need it.
        product: Dict[Tuple[int, int], List[Tuple[Tuple[int, int], CharSet]]] = {}

        def pair_edges(pair):
            found = product.get(pair)
            if found is None:
                budget.spend()
                found = []
                first, second = pair
                if first != second and intersect(reads[first], reads[second]).is_empty():
                    product[pair] = found
                    return found
                for target_a, label_a in edges[first]:
                    if component_of[target_a] != index:
                        continue
                    for target_b, label_b in edges[second]:
                        if component_of[target_b] != index:
                            continue
                        common = intersect(label_a, label_b)
                        if not common.is_empty():
                            found.append(((target_a, target_b), common))
                product[pair] = found
            return found

        diagonal = [(state, state) for state in sorted(members)]
        parts = _strongly_connected(
            diagonal, lambda pair: [following for following, _ in pair_edges(pair)]
        )
        for part in parts:
            on_diagonal = sorted(pair for pair in part if pair[0] == pair[1])
            if not on_diagonal or all(pair[0] == pair[1] for pair in part):
                continue
            inside = set(part)
            home = on_diagonal[0]
            there = _shortest(home, lambda pair: pair[0] != pair[1], pair_edges, inside)
            back = _shortest(there[-1][0], lambda pair: pair == home, pair_edges, inside)
            steps = there[1:] + back[1:]
            pairs = [home] + [pair for pair, _ in steps]
            findings.append(
                EdaFinding(
                    state=home[0],
                    cycle_a=tuple(pair[0] for pair in pairs),
                    cycle_b=tuple(pair[1] for pair in pairs),
                    labels=tuple(label for _, label in steps),
                )
            )
            break
    return findings


def _shortest(start, is_goal, node_edges, allowed) -> List[tuple]:
    """Breadth-first path from ``start`` to the first node, other than ``start``
    itself, that satisfies ``is_goal``, through ``allowed`` nodes only. Returns
    ``[(start, None), (node, label), ...]``. The caller knows such a path exists."""
    parent: Dict[object, tuple] = {}
    queue = deque([start])
    seen = {start}
    while queue:
        node = queue.popleft()
        for following, label in node_edges(node):
            if following not in allowed:
                continue
            if is_goal(following):
                path = [(following, label)]
                step = node
                while step != start:
                    before, step_label = parent[step]
                    path.append((step, step_label))
                    step = before
                path.append((start, None))
                path.reverse()
                return path
            if following not in seen:
                seen.add(following)
                parent[following] = (node, label)
                queue.append(following)
    raise AssertionError("no path inside a strongly connected part")


def _find_ida(
    edges: Edges,
    components: List[List[int]],
    component_of: List[int],
    cyclic: List[bool],
    intersect: _CountedIntersections,
    reads: List[CharSet],
) -> List[IdaFinding]:
    """For cyclic ``p`` and ``q`` in different components, with ``q`` reachable from
    ``p``: is ``(p, q, q)`` reachable from ``(p, p, q)`` in the triple product? Pairs
    inside one component need no search: there IDA would imply EDA, which the caller
    has ruled out. One finding per ordered pair of components is enough."""
    budget = _Budget("MAX_TRIPLE_NODES", limits.MAX_TRIPLE_NODES)
    reaches = _component_reach(edges, components, component_of)
    findings: List[IdaFinding] = []
    order = [index for index in range(len(components)) if cyclic[index]]
    # Components are in reverse topological order: every edge points to a lower index,
    # so a lower index never reaches a higher one. Going from high to low visits a
    # component before the ones it reaches.
    for from_index in reversed(order):
        for to_index in reversed(order):
            if to_index == from_index or not (reaches[from_index] >> to_index) & 1:
                continue
            finding = _ida_between(
                edges, components, component_of, reaches, from_index, to_index, budget,
                intersect, reads,
            )
            if finding is not None:
                findings.append(finding)
    return findings


def _component_reach(
    edges: Edges, components: List[List[int]], component_of: List[int]
) -> List[int]:
    """For each component, a bit set of the components reachable from it, itself
    included."""
    reaches = [0] * len(components)
    # Reverse topological order: everything a component points to is done first.
    for index, members in enumerate(components):
        bits = 1 << index
        for state in members:
            for target, _ in edges[state]:
                if component_of[target] != index:
                    bits |= reaches[component_of[target]]
        reaches[index] = bits
    return reaches


def _ida_between(
    edges: Edges,
    components: List[List[int]],
    component_of: List[int],
    reaches: List[int],
    from_index: int,
    to_index: int,
    budget: _Budget,
    intersect: _CountedIntersections,
    reads: List[CharSet],
) -> Optional[IdaFinding]:
    def middle_allowed(state: int) -> bool:
        component = component_of[state]
        return bool((reaches[from_index] >> component) & 1) and bool(
            (reaches[component] >> to_index) & 1
        )

    def triple_edges(triple):
        first, middle, third = triple
        found = []
        if intersect(intersect(reads[first], reads[third]), reads[middle]).is_empty():
            return found
        # The first and third paths are held to one component each, so they are
        # paired first; the middle path, which may be anywhere between, comes last.
        for target_a, label_a in edges[first]:
            if component_of[target_a] != from_index:
                continue
            for target_c, label_c in edges[third]:
                if component_of[target_c] != to_index:
                    continue
                common = intersect(label_a, label_c)
                if common.is_empty():
                    continue
                for target_b, label_b in edges[middle]:
                    if not middle_allowed(target_b):
                        continue
                    shared = intersect(common, label_b)
                    if not shared.is_empty():
                        found.append(((target_a, target_b, target_c), shared))
        return found

    for p in sorted(components[from_index]):
        for q in sorted(components[to_index]):
            start = (p, p, q)
            goal = (p, q, q)
            parent: Dict[Tuple[int, int, int], tuple] = {}
            queue = deque([start])
            budget.spend()
            seen = {start}
            while queue:
                triple = queue.popleft()
                for following, label in triple_edges(triple):
                    if following in seen:
                        continue
                    budget.spend()
                    seen.add(following)
                    parent[following] = (triple, label)
                    if following == goal:
                        return _ida_finding(p, q, start, goal, parent)
                    queue.append(following)
    return None


def _ida_finding(p, q, start, goal, parent) -> IdaFinding:
    triples = [goal]
    labels: List[CharSet] = []
    node = goal
    while node != start:
        before, label = parent[node]
        labels.append(label)
        triples.append(before)
        node = before
    triples.reverse()
    labels.reverse()
    return IdaFinding(
        p=p,
        q=q,
        path_p=tuple(triple[0] for triple in triples),
        path_pq=tuple(triple[1] for triple in triples),
        path_q=tuple(triple[2] for triple in triples),
        labels=tuple(labels),
    )


def _longest_chain(
    findings: List[IdaFinding],
    edges: Edges,
    components: List[List[int]],
    component_of: List[int],
) -> Tuple[IdaFinding, ...]:
    """The most IDA findings that can follow one another: each crossing on its own
    stretch of input, the next one starting at a state the previous one's ``q`` can
    reach, through any states at all (docs/04-theory.md section 5, "Degree"). In
    ``a*a*b*b*`` the two findings share no component, yet they chain.

    ``best[c]`` is the longest chain whose first finding starts at a state reachable
    from component ``c``, itself included. Within a component every state reaches every
    other, so components are enough. The graph of components is acyclic and Tarjan's
    order puts every edge's target first, so one pass in index order settles it."""
    starting_in: Dict[int, List[IdaFinding]] = {}
    for finding in findings:
        starting_in.setdefault(component_of[finding.p], []).append(finding)
    best_length = [0] * len(components)
    # How the best chain from each component goes on: a finding taken here, or a move
    # to another component, or nothing.
    best_step: List[Optional[Tuple[str, object]]] = [None] * len(components)
    for index, members in enumerate(components):
        for finding in starting_in.get(index, ()):
            length = 1 + best_length[component_of[finding.q]]
            if length > best_length[index]:
                best_length[index] = length
                best_step[index] = ("finding", finding)
        for state in sorted(members):
            for target, _ in edges[state]:
                following = component_of[target]
                if following != index and best_length[following] > best_length[index]:
                    best_length[index] = best_length[following]
                    best_step[index] = ("move", following)
    chain: List[IdaFinding] = []
    index = max(range(len(components)), key=lambda c: (best_length[c], -c))
    while best_step[index] is not None:
        kind, value = best_step[index]
        if kind == "finding":
            chain.append(value)
            index = component_of[value.q]
        else:
            index = value
    return tuple(chain)
