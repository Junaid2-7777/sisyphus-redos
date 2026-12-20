# Architecture

How Sisyphus is built. The behaviour it must produce is in
[02-product-spec.md](02-product-spec.md). The reasoning is in [04-theory.md](04-theory.md).

## 1. Constraints that shape the design

| Constraint | Consequence |
|---|---|
| Must run from a fresh clone with no install | Python standard library only. The package directory sits at the repository root so `python -m sisyphus` works |
| Judges may have an old Python | Floor is 3.9. No `match` statements, no `X \| Y` annotations evaluated at run time, no features newer than 3.9 |
| Must never hang | No recursion on input-sized structures. Every loop over input-sized work has a counter and a limit. No wall-clock limits in the core |
| Must be deterministic | No iteration over sets where order reaches the output. No timestamps. No randomness outside tests, and tests use fixed seeds |
| Must be readable by a judge in one sitting | One module per stage, each under about 300 lines, each with a docstring stating the invariant it protects |
| Tests must be independent of the code they test | The reference for syntax and match results is CPython's `re`. The reference for cost is a matcher that shares no code with the analysis beyond the compiled program |

## 2. Repository layout

```
sisyphus-redos/
  README.md
  LICENSE
  ascii-art.txt             # logo for the tier 2 terminal interface (product spec 13)
  handoff.md                # where the build stands and what comes next, for the next agent
  pyproject.toml            # metadata only: name, version, python >= 3.9, no dependencies
  sisyphus/
    __init__.py             # version, public function check()
    __main__.py             # python -m sisyphus
    cli.py                  # argument parsing, commands, exit codes, prompt
    pattern_input.py        # bounded UTF-8 input for files, stdin and prompt lines
    errors.py               # error types and caret rendering
    charset.py              # sets of code points as sorted intervals
    syntax.py               # tree node types
    scanner.py              # tokens, escapes and character classes, read as CPython reads them (used by parser.py; not scan.py)
    parser.py               # pattern text -> tree
    program.py              # tree -> instructions
    matcher.py              # reference backtracking matcher with step counter
    automaton.py            # instructions -> automaton T
    ambiguity.py            # EDA and IDA tests on T
    alphabet.py             # atoms: the characters T cannot tell apart
    paths.py                # most paths on one string, for the LINEAR rule
    witness.py              # prefix, pump, suffix construction
    measure.py              # step budget, runs on the matcher, growth classification
    confirm.py              # run the attack on the host re in a child process
    verdict.py              # result types and decision procedure
    report.py               # text and JSON rendering
    scan.py                 # find regexes in Python source
    limits.py               # every limit as a named constant
    budget.py               # Budget: units of work spent against one limit; raises AnalysisBudgetExceeded past it
  tests/
    __init__.py
    ...                     # see 06-test-plan.md
  corpus/
    incidents.json          # real-world patterns with sources
    textbook.json           # classic examples with expected verdicts
    safe.json               # patterns that must be LINEAR
  tools/
    mutate.py               # mutation run (tier 2)
    evidence.py             # regenerates the numbers quoted in the README
  docs/
  .github/workflows/ci.yml  # test matrix
```

## 3. Pipeline

```
pattern text
   |  parser.py
   v
syntax tree  ------------------------------.
   |  program.py (exact)                   |  program.py (analysis form)
   v                                       v
exact program                        analysis program
   |                                       |  automaton.py
   |                                       v
   |                                  automaton T
   |                                       |  ambiguity.py
   |                                       v
   |                              findings: none / IDA / EDA
   |                                       |  witness.py
   |                                       v
   |                              candidate attack strings
   |  matcher.py                           |
   '--------------> measure.py <-----------'
                        |
                        v
                   verdict.py  --->  report.py / JSON
                        |
                        '--(optional)--> confirm.py
```

Two programs are compiled from one tree. The **exact program** keeps counted loops as
counters and is what the reference matcher runs. The **analysis program** expands or
widens counted loops so that it has finite control and can be turned into an automaton.
Both come from the same compiler function with one switch.

`verdict.py` is the only module that knows the decision procedure. Everything upstream
is a pure function of its input.

## 4. Data structures

### 4.1 Character sets (`charset.py`)

A set of Unicode code points stored as a sorted tuple of disjoint, non-adjacent
inclusive intervals: `((48, 57), (97, 122))`. Immutable and hashable.

| Operation | Notes |
|---|---|
| `CharSet(intervals)`, `CharSet.from_intervals(intervals)`, `CharSet.of(chars)`, `CharSet.single(code_point)`, `CharSet.range(lo, hi)`, `CharSet.ANY`, `CharSet.EMPTY` | Constructors. Intervals are normalised; a reversed or out-of-range interval raises `ValueError` |
| `union`, `intersect`, `negate`, `subtract` | Linear merges. `negate` is over `0..0x10FFFF` and is cached on the set, in both directions |
| `contains(code_point)` | Binary search |
| `is_empty()`, `size()` | `size` is the number of code points |
| `sample()` | A representative code point (an `int`), or `None` for the empty set, preferring `a-z`, then `A-Z`, then `0-9`, then printable ASCII, then the lowest code point. Deterministic |
| `digit_class(ascii_only)`, `space_class(ascii_only)`, `word_class(ascii_only)`, `class_escape_set(letter, ascii_only)` | Module functions for `\d`, `\s`, `\w` and (through `class_escape_set`) their negations. The ASCII sets are constants. The Unicode ones are built lazily on first use from `str.isdecimal`, `str.isspace`, `str.isalnum` plus `_`, scanning all code points once, then cached with their negations |
| `SetOperations(work)` | Intersection and union charged to a `Budget` of `MAX_CHARSET_WORK`, with equal sets made one object and intersections remembered up to `MAX_CACHED_INTERVALS` intervals. One per automaton built and one per ambiguity test (section 5.2) |

The normalised form means two equal sets are equal as tuples, which the automaton relies
on for state identity.

### 4.2 Syntax tree (`syntax.py`)

Small immutable node classes. Every node carries `start` and `end` offsets into the
pattern, used for error carets and the "why" block.

| Node | Fields |
|---|---|
| `Empty` | |
| `Char` | `charset` |
| `Cat` | `items` |
| `Alt` | `options`, in priority order |
| `Repeat` | `body`, `min`, `max` (`None` for unbounded), `greedy` |
| `Group` | `body`, `index` (`None` if non-capturing), `name` |
| `Assert` | `kind`: `BOS`, `EOS`, `DOLLAR`, `LINE_START`, `LINE_END`, `WORD_BOUNDARY`, `NOT_WORD_BOUNDARY` |

Parsed flags, the group count and the group names are returned alongside the tree, in
a `ParsedPattern`. Node equality, hashing and repr walk the tree with an explicit stack,
so a tree at the nesting limit cannot exhaust the interpreter stack.

### 4.3 Program (`program.py`)

`build_program(parsed: ParsedPattern, analysis: bool = False) -> Program`. A `Program`
holds `instructions`, a tuple of plain tuples whose first element is the opcode string,
plus `group_count`, `loop_count`, `widened` (see "The analysis program") and `word`, the `CharSet` that `\b` and `\B` treat as word characters
(`\w` under the pattern's ASCII flag or not). Addresses are indexes into
`instructions`.

| Instruction | Matcher behaviour |
|---|---|
| `("CHAR", charset)` | Fail at end of input or if the character is not in the set. Otherwise advance |
| `("SPLIT", first, second)` | Push `second` as a backtrack point, continue at `first` |
| `("JMP", target)` | Continue at `target` |
| `("ASSERT", kind)` | Fail unless the condition holds at the current position. `kind` is one of the `syntax` assertion kinds |
| `("SAVE", slot)` | Record the position in capture slot `slot`, with undo on backtrack. Group `k` (from 1) uses slots `2k - 2` (start) and `2k - 1` (end) |
| `("LOOP_INIT", loop)` | New activation of loop `loop`: count = 0, last iteration start = none, both with undo |
| `("LOOP_CHECK", loop, min, max, greedy, body, exit)` | If count < min: go to `body`. If count = max: go to `exit`. Otherwise greedy goes to `body` and pushes `exit`; lazy goes to `exit` and pushes `body`. `max` is `None` for no upper bound |
| `("LOOP_ITER", loop)` | If count >= min: fail if the position equals the last iteration start, otherwise make the position the last iteration start. Then increment the count. Both changes with undo |
| `("MATCH",)` | Succeed. In `fullmatch` mode, fail instead unless at the end of input |

Iterations below the minimum neither check nor record the last iteration start. Only
this reading explains why `(x(a*)+)*$` is exponential on CPython
([10-experiments.md](10-experiments.md) section 5.2): after the mandatory empty
iteration of `(a*)+`, one optional empty iteration is still allowed, so there are two
ways past the loop at each `x`. Had the mandatory iteration recorded its start, there
would be one way and the pattern would be linear.

Compilation, node by node. Loops are numbered from 0 in the order their `LOOP_INIT`
appears.

| Node | Code |
|---|---|
| `Empty` | nothing |
| `Char` | `CHAR` |
| `Cat` | each item in order |
| `Alt` of `n` options | for each option but the last: `SPLIT here+1, next`, the option, `JMP end`; then the last option. `next` is the address after that option's `JMP`, `end` the address after the last option |
| `Group` with an index | `SAVE start slot`, body, `SAVE end slot` |
| `Group` without an index | body |
| `Assert` | `ASSERT kind` |
| `Repeat` | as below |

```
      LOOP_INIT  L
head: LOOP_CHECK L, min, max, greedy, body, exit
body: LOOP_ITER  L
      <body instructions>
      JMP head
exit:
```

The program ends with `MATCH`. Group 0 has no slots: the matcher knows where the match
started and where `MATCH` was reached. Counted repeats are not unrolled in the exact
program, so `a{1000}` is the same size as `a*`. A program longer than `MAX_PROGRAM_SIZE` instructions raises
`TooLarge` naming the program size.

Compilation is iterative, driven by an explicit work stack, so nesting depth cannot
overflow the interpreter stack.

#### The analysis program

`build_program(parsed, analysis=True)` gives the program the automaton is built from. It
differs from the exact program only in loops whose count needs a counter, so for a
pattern without them the two are equal.

- A **natural loop** has minimum 0 or 1 and maximum 0, 1 or none: `*`, `+`, `?`,
  `{0}`, `{1}`, `{0,1}`, `{1,}`. It compiles exactly as in the exact program. Whether
  its count is below the minimum or at the maximum can be read off the ε-walk
  (section 5.2), so it needs no copies. Copying the body of `+` instead would double
  the program at every level of nesting.
- A **counted loop** is any other: minimum 2 or more, or a finite maximum of 2 or more.
  It is written out as copies of its body:

```
      LOOP_INIT L
      ITER_MANDATORY L      copies 1 .. min, each followed by the body
      <body>
      ...
      SPLIT body_k, exit    copies min+1 .. max (lazy: SPLIT exit, body_k)
body_k: ITER_OPTIONAL L
      <body>
      ...
exit:
```

  With no maximum, the mandatory copies are followed by one loop:
  `head: SPLIT body, exit` (lazy: reversed), `body: ITER_OPTIONAL L`, the body,
  `JMP head`.
- Copies keep the loop ids of the loops inside them. Each copy enters those loops
  through its own `LOOP_INIT`, so two activations of one id never overlap.
- `("ITER_MANDATORY", loop)` and `("ITER_OPTIONAL", loop)` appear only in analysis
  programs. A mandatory iteration neither checks nor records where it started. An
  optional one obeys the empty-iteration rule. This is exactly what `LOOP_ITER` does
  with the count the copy stands for.
- **Copy budget.** A counted loop costs as many body copies as it writes out (its
  maximum, or its minimum plus one when unbounded), multiplied by the copies of every
  written-out counted loop around it. Counted loops are taken in the order their
  `LOOP_INIT` appears, and each is written out if adding its cost keeps the running
  total at most `MAX_COUNTED_COPIES` (64). A loop that does not fit adds nothing, so a
  later, smaller one may still be written out. A widened loop adds no copies of its
  own, so the loops inside it are charged only the copies of the written-out loops
  around it.
- **Widening.** A counted loop over the budget becomes the natural loop with minimum
  `min(m, 1)` and no maximum, if its body cannot match the empty string. Every real path
  then has a distinct image: each iteration consumes a character, so the empty-iteration
  rule never refuses one, and every choice the real loop makes is still available. If
  the body can match the empty string, widening could lose real paths (mandatory empty
  iterations are exempt from the rule, the widened ones are not), so analysis stops with
  `AnalysisBudgetExceeded` for counted repeat copies. "Can match the empty string" is
  read from the tree with every assertion counted as able to, which errs on the side of
  stopping. The error's `value` is the running total the loop would have made.
- `Program.widened` lists the loop ids that were widened, in ascending order, so that
  callers know the automaton over-approximates. It is empty in an exact program.
  `loop_count` is the same as in the exact program.
- An analysis program longer than `MAX_PROGRAM_SIZE` raises `AnalysisBudgetExceeded`
  for program size, not `TooLarge`, with its length when the check found it too long as
  the `value`:
  callers compile the exact program first, so the pattern itself was within limits.
  The size is checked as the program grows, so the copy budget, decided before
  compiling, is the error a pattern that breaks both limits gets.

`AnalysisBudgetExceeded` (in `errors.py`) is a `SisyphusError` with `limit`, `value` and
`maximum`, like `TooLarge`. It means the analysis could not finish, and leads to
`UNPROVEN` with the reason "analysis budget" ([02-product-spec.md](02-product-spec.md)
section 9), never to `LINEAR`.

### 4.4 Automaton (`automaton.py`)

`build_automaton(program, mode) -> Automaton`, from an analysis program, for `mode`
`"match"`, `"fullmatch"` or `"search"` (`"match"` and `"fullmatch"` give the same `T`;
only acceptance differs, and `T` has none).

- `states`: a tuple of `State(instruction, charset, copy)`. `instruction` is the address
  of a `CHAR`, or `None` for the search-mode `RETRY` state. `charset` is the effective
  set: the `CHAR`'s set narrowed by look-ahead constraints on the ε-path that arrived
  here (for `RETRY`, `ANY`). `copy` counts from 1. A state id is its index.
- `transitions`: per state, a tuple of `Transition(target, label)` in priority order.
  `label` is a non-empty `CharSet`, a subset of the source's `charset`.
- `initial`: the state ids `T` starts in, in priority order, with one entry per
  ε-path from the program start (so a state reached by two ε-paths appears as two
  copies, each once). In search mode `RETRY` comes last.
- `accepts`: per state, a tuple of `Accept(label, next_chars, at_end)`: after this state
  consumes a character in `label`, an ε-path reaches `MATCH` provided the next character
  is in `next_chars`, or the input ends there and `at_end` is true. One entry per
  ε-path, in priority order, even when two are equal.
  `initial_accepts`: the same for the program start, with `label` `None`. Accepts are
  the same in every mode; `fullmatch` only differs in which of them a caller uses.
- `retry`: the id of `RETRY`, or `None`.

`count_consumptions(automaton, text) -> tuple` gives, for each position `i` of `text`
(`len(text)` entries),
the number of paths of `T` labelled `text[:i]` that end in a state other than `RETRY`
whose `charset` contains `text[i]`. Those are the matcher's successful `CHAR` steps at
position `i`, which is what the path-count agreement test compares
(`matcher.count_consumptions`, section 5.6). The two are equal when the program has no
`DOLLAR` and no widened loop. Otherwise `T` over-approximates
([04-theory.md](04-theory.md) section 7) and its count is at least the matcher's at
every position.

## 5. Algorithms

### 5.1 Parser (`parser.py`)

Hand-written, single pass, explicit stack of open groups. No recursion. Split in two:
`scanner.py` reads tokens, escapes and classes; `parser.py` handles structure, groups,
quantifiers, flags and the order of error checks.

- A `Scanner` over the pattern reads one *token* ahead, where a token is one character
  or a backslash and the character after it, with `get`, `match`, `tell`, `seek`,
  `get_while`, `get_until` and `error`. This is CPython's reading granularity, and it
  decides which error surfaces first: a trailing lone backslash, for instance, is
  reported as soon as the token before it is read.
- Flag `x` is handled by the parser when it reads the next unit: whitespace and `#`
  comments outside classes are skipped there, exactly where Python skips them.
- Quantifier parsing follows Python's rule for `{`: read digits, optional comma, digits,
  then require `}`. If that shape is not found, rewind and treat `{` as a literal.
- Unsupported constructs are parsed in full, recorded, and reported only once the whole
  pattern is known to be valid. Each leaves a placeholder of the right width, because
  CPython's lookbehind width check counts it.
- Order of checks when several problems exist (docs/03-regex-dialect.md section 5): the
  pattern length first, before parsing; then any syntax error, as CPython reports it;
  then the nesting depth limit; then the first unsupported construct in reading order.
  The differential test pins the syntax errors against `re.compile`.

### 5.2 Automaton construction (`automaton.py`)

Input: an analysis program and a mode. Output: the automaton `T` of section 4.4,
defined in [04-theory.md](04-theory.md) section 4.

**Sources.** ε-paths are enumerated from three kinds of source: the program start
(before any character; the previous position is the start of the string), each state
(after it consumes a character `c`; the previous character is `c`), and in search mode
`RETRY` (after it consumes any character; the next start position follows it).

**ε-path enumeration.** From a source, a depth-first walk over non-consuming
instructions, in priority order, carrying:

- `fresh`: loops initialised on this walk that have not started an iteration. Their
  count is 0. Any other loop met on a walk has count 1 or more, because its body can
  only be entered through `LOOP_ITER`.
- `started`: loops that started an optional iteration on this walk, at this position.
- `prev`, `next`: what the previous and the next character must be. Each is a
  `CharSet` plus a flag: "or the start of the string" for `prev`, "or the end of the
  string" for `next`. Both start as `ANY` with the flag set.

| Instruction | Action |
|---|---|
| `SPLIT a, b` | Walk `a`, then `b` |
| `JMP a` | Continue at `a` |
| `SAVE` | Continue |
| `LOOP_INIT L` | Add `L` to `fresh`, remove it from `started`, continue |
| `LOOP_CHECK` (natural loop) | The count is 0 if `L` is in `fresh`, else at least 1. Below the minimum (minimum 1 and fresh): body only. At the maximum (maximum 0; or maximum 1 and not fresh): exit only. Otherwise both, body first if greedy |
| `LOOP_ITER L` | Mandatory if the minimum is 1 and `L` is in `fresh`. Remove `L` from `fresh`. If not mandatory: dead if `L` is in `started`, else add it |
| `ITER_MANDATORY L` | Continue |
| `ITER_OPTIONAL L` | Dead if `L` is in `started`, else add it and continue |
| `ASSERT kind` | Narrow `prev` and `next` as below. Dead if either becomes empty without its flag |
| `CHAR set` | End of the path: an arrival at this instruction, with effective set `set ∩ next` |
| `MATCH` | End of the path: an accept, with `prev` and `next` |

Assertions, with `W` the program's word set:

| Kind | `prev` | `next` |
|---|---|---|
| `BOS` | start only | |
| `EOS` | | end only |
| `LINE_START` | `\n`, or start | |
| `LINE_END` | | `\n`, or end |
| `DOLLAR` | | `\n`, or end (over-approximated: the real rule wants the `\n` to be last) |
| `WORD_BOUNDARY` | two branches: `W` and next not-`W` or end; or not-`W` or start, and next `W` | |
| `NOT_WORD_BOUNDARY` | two branches: `W` and next `W`; or not-`W` or start, and next not-`W` or end | |

The two branches of a boundary assertion are walked as two ε-paths, in the order of the
table. For any actual pair of characters at most one of them holds, so they never count
a real path twice.

The walk terminates, by induction on nesting depth. An optional iteration can start
at most once per activation of its loop on one walk, a mandatory one of a natural loop
at most once per activation, and written-out copies are acyclic. A loop is activated
again only by its `LOOP_INIT`, which sits outside it, so its activations on one walk are
bounded by the iterations of the loops around it.

That bounds each walk, not the work: a walk can have up to `MAX_EPSILON_PATHS` paths,
each as long as the program. So every instruction a walk dispatches counts one step
toward `MAX_EPSILON_STEPS`, summed over all the walks of one automaton. `LOOP_INIT`,
`LOOP_ITER` and `ITER_OPTIONAL` build new sets of the loops the path carries, which
copies them, so each also counts one more step per loop in the sets it leaves.
Going over raises `AnalysisBudgetExceeded`. Walks are cached by their start address
after following any `JMP`s, since a jump changes nothing a walk carries: the options
of an alternation all end in a jump to the same place, and share one walk.

A cached walk is still read again by every state that starts it, so each path end
considered for a state counts one check toward `MAX_TRANSITION_CHECKS`. That also
bounds the transitions of `T`, and so every later pass over them. Intersections, here
and in section 5.3, go through `charset.SetOperations`: each one not remembered costs
one unit of `MAX_CHARSET_WORK` per interval of its two operands, and is remembered
until the remembered results hold `MAX_CACHED_INTERVALS` intervals. Equal sets are made
one object, so that finding a remembered result is a lookup by identity: an operand
met for the first time that equals a known set but is another object costs its
intervals once, for the comparison, and results come back as the known set they
equal. One budget of each kind is made per automaton built.

**Ends of a path.** A path from source `s` ends usefully when:

- It arrives at a `CHAR` with a non-empty effective set, and the edge is possible: from
  the program start, `prev` allows the start of the string; from a state or `RETRY`,
  the label (the source's `charset` intersected with `prev`'s set) is non-empty.
- It reaches `MATCH` under the same condition: an `Accept` for `s`.

Other paths are dead. Every path counts toward `MAX_EPSILON_PATHS` per source; going over
raises `AnalysisBudgetExceeded`.

**States and copies.** The target of an arrival is the key `(instruction, effective
set)`. If source `s` has `k` arrivals with the same key, in priority order, they go to
copies `1..k` of that key, each by its own edge (for the program start: each copy
enters `initial` once). A key gets as many copies as the largest `k` over all sources.
All copies of a key have the same outgoing edges, because what happens after a `CHAR`
depends only on the instruction and the character consumed. This is what preserves path
multiplicity: in `(a+)+`, `CHAR a` is reachable from itself by two ε-paths, so it gets
two copies, and the pair `(copy 1, copy 2)` is the off-diagonal node that reveals EDA.

States are numbered in order of discovery by a breadth-first walk: first the entries of
`initial` in order (`RETRY` last), then the targets of each state in turn, in priority
order. The numbering is deterministic and every state is reachable. More than
`MAX_AUTOMATON_STATES` states raises `AnalysisBudgetExceeded`.

**Search mode.** `RETRY` has set `ANY`. Its edges are one per ε-path from the program
start, taken with `RETRY`'s character as the previous character, then one to itself on
`ANY`. It is last in `initial`. This is the matcher's order: an attempt at the next start
position comes before the attempts at the positions after it.

### 5.3 Ambiguity tests (`ambiguity.py`)

`analyse(automaton) -> Ambiguity`, a named tuple of:

- `kind`: `"finite"`, `"polynomial"` or `"exponential"`.
- `degree`: for `"polynomial"`, the `d` of step 3 below; otherwise `None`.
- `eda`: a tuple of `EdaFinding(state, cycle_a, cycle_b, labels)`: two different cycles
  from `state` back to itself, as tuples of state ids starting and ending at `state`, of
  equal length, and `labels`, a tuple of non-empty `CharSet`s, one per step, each the
  intersection of the two cycles' labels at that step. At most one finding per strongly
  connected component of `T`.
- `ida`: a tuple of `IdaFinding(p, q, path_p, path_pq, path_q, labels)`: three paths of
  equal length, `p` to `p`, `p` to `q` and `q` to `q`, and the per-step intersection of
  their labels. At most one finding per ordered pair of components: the first found,
  trying each `p` of the first component and each `q` of the second in id order.
  Ordered by `p`'s component, then `q`'s, each from the last component Tarjan's
  algorithm finishes to the first.
- `chain`: for `"polynomial"`, `d` of the findings in `ida`, first to last, each
  starting at a state the previous one's `q` reaches (step 3); otherwise empty. Ties
  are broken so the output is fixed: the chain starts from the component finished
  first among those with a longest chain. From each component it takes the first
  finding in `ida` order that gives the longest chain there, and only moves along `T`
  when that gives a strictly longer one, trying states in id order and their
  transitions in order.

All graph algorithms are iterative. Exceeding `MAX_PAIR_NODES` or `MAX_TRIPLE_NODES`
explored product nodes raises `AnalysisBudgetExceeded`. So does exceeding
`MAX_PRODUCT_STEPS`, which counts the work at the nodes. The searches only loop over
transitions that can take part: for the pair search and the first and third paths of
the triple search, each state's transitions inside its own component, listed once;
for the middle path, the transitions to a component reachable from `p`'s and reaching
`q`'s, listed for each state the first time a search needs it, one step per
transition looked at. Each combination of transitions tried is one intersection and
one step. Before that, a node off the diagonal is checked against what its states
read (the union of each state's outgoing labels, equal labels merged first): one
intersection for a pair node, two for a triple node, and a node whose states read no
character in common has no edges. Diagonal pair nodes skip the check. Unions and
intersections also count toward `MAX_CHARSET_WORK`, as in section 5.2, with a budget of
their own per analysis. A pair node counts once per
component of `T` it is explored in, summed over the components. A triple node counts
once per search it is reached in, summed over the searches. Every IDA pair of
components the search finds gets its finding.

`T` has at most one transition from a state to any one target (two ε-paths to the same
place take different copies). `analyse` refuses an automaton without this property,
since its findings name paths by their states.

**Step 0: cycles of `T`.** Tarjan's algorithm for strongly connected components, started
from each state in id order and following transitions in order, so the order in which
components finish is fixed. A state
is *cyclic* if its component has an edge inside it. If no state is cyclic, the kind is
`"finite"` immediately (bounded input, bounded paths).

**Step 1: EDA.** For each component with a cycle, build the pair product restricted to
pairs of states of that component, from its diagonal nodes. An edge `(p, p') -> (r, r')`
exists when `p -> r` and `p' -> r'` have labels with a common character. Any strongly
connected component of the pair product with a diagonal node and an off-diagonal node is
EDA: kind `"exponential"`.

**Step 2: IDA.** If there is no EDA: for each ordered pair of cyclic states `p != q` in
different components, `q` reachable from `p`, search the triple product from `(p, p, q)`
for `(p, q, q)`. The first component of a triple stays in `p`'s component and the third
in `q`'s; an edge needs a character common to all three labels. Pairs inside one
component are not searched, because there IDA implies EDA: if `p -> p`, `p -> q` and
`q -> q` all read `w`, and `q -> p` reads `v`, then `p w p w q v p` and `p w q w q v p`
are two different cycles at `p`, both reading `wwv`. No pair found: kind `"finite"`,
the proof path to `LINEAR`.

**Step 3: degree.** `d` is the most IDA findings that can follow one another, each
starting at a state the previous one's `q` reaches through any states at all (or at
that `q` itself). Each crossing then has its own stretch of input, so on a string that
pumps every finding about `n` times there are about `n^d` paths. In `a*a*b*b*` the
findings `(a*, a*)` and `(b*, b*)` share no component, yet they chain: `d = 2`, and the
matcher's steps grow like `n^3`. Computed as a longest path over the components of
`T`, which form an acyclic graph: from each component, either take a finding that
starts there (one more) or move along an edge of `T` to another component (no more).
The predicted step exponent is `d + 1`.

### 5.4 Witness construction (`alphabet.py`, `paths.py`, `witness.py`)

Three small modules turn an ambiguity finding into attack strings. Each charges its work
to the limits named below and raises `AnalysisBudgetExceeded` past them.

**Alphabet (`alphabet.py`).** `atoms(automaton) -> Tuple[CharSet, ...]` partitions every
code point into *atoms*: non-empty sets such that each character set that appears in
`T` (every state's set, every transition label, every `Accept`'s `label` when not
`None` and its `next_chars`, including those of `initial_accepts`) either contains an atom or is disjoint from it. Two
characters in the same atom are therefore interchangeable everywhere in `T`. The atoms
are built by refinement: start from the one atom `ANY`; for each distinct set `L` of
`T`, in the order first met (states, then transitions, then accepts, each in index
order, then `initial_accepts`), replace each atom `A` by `A ∩ L` and `A − L`, dropping empty parts. The result
is sorted by smallest code point. Set operations are charged to `MAX_CHARSET_WORK`;
more than `MAX_ALPHABET_ATOMS` atoms raises. A search over strings uses one character
per atom, `chr(atom.sample())`.

**Path bound (`paths.py`).** For a finitely ambiguous `T` (no IDA), `most_paths(automaton,
atoms, cap) -> Optional[int]` returns the most paths `T` has on any one string, or
`None` if some string has more than `cap`. A *count vector* maps each state to the
number of paths of `T` that end there. The vector for the empty string counts each entry
of `automaton.initial` once (a state listed twice counts twice). Reading a character `c`
maps a vector `v` to `v'(t) = sum over states s and transitions s -> t whose label
contains c of v(s)`. The number of paths on a string is the sum of its vector, `RETRY`
included. A breadth-first search over the distinct non-zero vectors reachable with one
character per atom finds the largest sum; it ends because finite ambiguity bounds every
entry. Expanding one vector on one atom costs `1 + sum over its states s of
len(transitions[s])` steps of `MAX_SET_SEARCH_STEPS`.

**Candidates (`witness.py`).** `candidates(automaton, ambiguity, atoms) ->
Tuple[Candidate, ...]`. A `Candidate` holds `prefix`, `pump` and `suffix` strings, the
`finding` it came from, and `total_failure`, true when the suffix comes from the
total-failure search below.

- **Pump.** One character per entry of the finding's `labels`:
  `chr(label.sample())`. For an `EdaFinding` that is the word of its two cycles; for an
  `IdaFinding` the word of its three paths.
- **Pivot.** The state the pump starts from: `state` for EDA, `p` for IDA.
- **Prefix.** The shortest string that takes some path from an entry of
  `automaton.initial` to the pivot: a breadth-first search over states, trying each
  state's transitions in priority order and reading `chr(label.sample())` on each. The
  search first avoids passing through any *accepts-anywhere* state other than the
  pivot: a state with an `Accept` whose `next_chars` is every character and whose
  `at_end` is true, so that any path through it can succeed whatever follows. If that
  finds nothing, it searches again without the restriction. A pivot in
  `automaton.initial` has the empty prefix.
- **Configurations.** A configuration is `(states, pending, pending_end)`: the set of
  states the paths are in, the characters that would let an accept fire if read next,
  and whether ending the string here would let one fire. The start configuration is
  `(set(initial), union of next_chars of initial_accepts, any at_end of
  initial_accepts)`. Reading `c` from `(S, P, E)` gives `(S', P', E')`: `S'` the targets
  of transitions from `S` whose label contains `c`; `P'` the union of `next_chars` and
  `E'` the `or` of `at_end` over the accepts `a` of states in `S` with `c` in
  `a.label`. Reading `c` *fires an accept* if `c` is in `P`; ending the string fires one
  if `E` is true.
- **Pumped configuration.** Read the prefix, then the pump repeatedly, from the start
  configuration (accepts may fire here: only the suffix must avoid them), until the
  configuration after a whole pump repeats one seen after an earlier whole pump. The
  pumped configuration is the union of the configurations in that cycle: the union of
  the state sets and of the pending sets, and the `or` of the pending flags. Every
  configuration after many pumps is contained in it, and a larger configuration can
  only fire more accepts, so a suffix that fires nothing from it fires nothing after
  any large number of pumps.
- **Total-failure suffix.** The shortest string `y`, by breadth-first search from the
  pumped configuration over one character per atom (atoms in order), such that no
  character of `y` fires an accept and ending after `y` fires none either. The empty
  suffix qualifies if the pumped configuration's flag is false.
- **Fallback suffixes**, used only when no total-failure suffix exists: the same search
  restricted to the *pumped states* (the states on the finding's paths: both cycles for
  EDA, all three paths for IDA), with accepts of other states ignored; then each
  one-character suffix, one per atom in order; then the empty suffix. The one-character
  suffixes cover patterns that always match in the end but are slow on the way:
  `a*a*a*a*$` in search mode matches the empty string at the end of any input, yet
  `'a' * n + '!'` costs about `n^4` steps first.
- **Cost.** Each configuration expanded on one character, and each character read while
  pumping, costs `1 + sum over its states s of (len(transitions[s]) +
  len(accepts[s]))` steps of `MAX_SET_SEARCH_STEPS`; each transition the prefix search
  looks at costs one.
- **Order.** Findings in the order `ambiguity` gives them (EDA findings for an
  exponential `T`, IDA findings for a polynomial one), stably sorted by pump length.
  Each finding gives its total-failure candidate, or else its fallback candidates. A
  candidate equal in prefix, pump and suffix to an earlier one is dropped. At most
  `MAX_CANDIDATES` are kept. A finding whose pivot no prefix reaches, or whose pump has
  an empty label, gives none.

Bridges between the pumps of a chained polynomial finding are tier 2 and not built: the
single-pump string can underestimate the degree ([04-theory.md](04-theory.md) section
11).

### 5.5 Measurement (`measure.py`)

Implements [04-theory.md](04-theory.md) section 9. Steps come from `matcher.run` on the
**exact** program, never the analysis one.

- `StepBudget` holds the steps left for one pattern and mode: its `allowance` is the
  smaller of `MAX_STEPS_PER_RUN` and the balance, and `try_spend(steps)` charges a
  positive count up to the allowance, or refuses without changing the balance.
- `Point(n, length, steps)` is one run on `prefix + pump * n + suffix`.
- `exponential_fit(points) -> Optional[float]`, a pure function over points with
  consecutive `n`: the geometric mean of the last five ratios `s(n+1) / s(n)` if the
  rule holds on the last six points, else `None`.
- `polynomial_fit(points) -> Optional[Tuple[int, float]]`, a pure function over points
  in increasing `n`: `(degree, last slope)` if the rule holds, else `None`. Slopes are
  taken over the attack string's length.
- `measure(program, mode, candidate, budget) -> Measurement`. `Measurement` holds `kind`
  (`"exponential"`, `"polynomial"` or `"not confirmed"`), `ratio`, `degree`, the
  `points` of the series that decided it, and for `"not confirmed"` a `reason`:
  `"no growth"` or `"measurement budget"`, and `out_of_total`, true when the pattern's
  total ran out during it, so that no later candidate can be measured.
- **Exponential series**, only for a candidate from an `EdaFinding`: `n = 1, 2, 3, ...`
  up to `EXPONENTIAL_PUMPS` (40). It stops as soon as `exponential_fit` succeeds, at the
  first run the per-run budget stops, or when the next attack string would be longer
  than `MAX_ATTACK_LENGTH`. If the per-run budget stopped it (and the total did not run
  out), `steep_exponential_fit` decides on the points so far: at least three of the
  last six, every ratio at least 1.9, the last two within 5%, the last at least 1000
  steps (open question T14, decided (b)).
- **Polynomial series**, for every candidate not found exponential: `n = 1`, then
  `max(n + 1, ceil(sqrt(2) * n))` (1, 2, 3, 5, 8, 12, 17, ...), reusing any run the
  exponential series already made at the same `n`. It stops at the first run the
  per-run budget stops, past `MAX_ATTACK_LENGTH`, or as soon as the last two slopes
  between points of at least 1000 steps are both below 1.3 (`SMALLEST_SLOPE -
  SLOPE_AGREEMENT`); then `polynomial_fit` decides on all its points. The early stop is
  a cost rule, not a proof: a flat series run to the per-run limit costs about
  2,000,000 steps, so without it unanchored `(a+)+`, whose candidates are all linear,
  spends the whole total on its first three candidates. If it fails after the per-run budget stopped the series and the last
  slope between points of at least 1000 steps was at least 1.6, the reason is
  `"measurement budget"`; otherwise `"no growth"`.
- **Running out.** Each run gets `budget.allowance` as its `budget`. A run the matcher
  stops (`BudgetExceeded`) is charged its full allowance and gives no point. If that
  allowance was smaller than `MAX_STEPS_PER_RUN`, the total ran out: the series ends
  and, unless the fit already succeeded, the measurement is `"not confirmed"` with
  reason `"measurement budget"`.

### 5.6 Reference matcher (`matcher.py`)

`run(program, text, mode="search", budget=MAX_STEPS_PER_RUN) -> RunResult`, where
`budget` is at least 0, `mode` is `"search"`, `"match"` or `"fullmatch"` and `RunResult` is a named tuple of
`match` (a `Match` or `None`) and `steps`. `Match` is a named tuple of `span`, a
`(start, end)` pair, and `groups`, a tuple with one entry per capturing group: a
`(start, end)` pair, or `None` if the group did not take part. These mirror
`m.span()` and `m.span(k)` of CPython's `re`.

- A loop over an explicit backtrack stack. State: program counter, input position, loop
  table (count and last iteration start per loop), capture slots.
- Backtrack stack entries: `(program counter, position, trail length)`.
- A **trail** records every overwrite of loop state or capture slots with the old value.
  Backtracking pops the trail back to the saved length. This is what makes loop
  bookkeeping correct under backtracking.
- A group's span is read from its two slots when `MATCH` succeeds. It is `None` unless
  both are set.
- One step is one instruction dispatched; backtracking itself costs nothing. `budget`
  is the most steps one call of `run` may take, across all start positions: the call
  that would dispatch step `budget + 1` raises `BudgetExceeded` (a `SisyphusError`)
  instead, whose `steps` is `budget`. A call that needs exactly `budget` steps
  completes.
- `search` tries start positions 0, 1, ..., `len(text)` in order, each a fresh attempt
  from the first instruction with fresh state, and returns the first match. Steps add up across start positions.
  `match` and `fullmatch` start at 0 only.
- `count_consumptions(program, text, mode, budget) -> tuple` runs the same instructions
  exhaustively: `MATCH` counts as a failure, so every path is explored, and in search
  mode every start position is tried. It returns, for each position `i`, how many `CHAR`
  steps succeeded there. Steps and budget work as in `run`.
- The empty-iteration rule is in `LOOP_ITER` and nowhere else.

The matcher shares the compiled program with the analysis and nothing else. It does not
import `automaton`, `ambiguity`, `witness` or `measure`.

**Blocked-prefix fallback (T15).** In search mode another branch can match at
position 0 and end the search before the pump is read, as `^a+` does in `^a+|a+$`.
`blocked_candidates` puts one character per atom before the shortest prefix, with one
character per atom (then nothing) as the suffix, at most `MAX_CANDIDATES`. Its prefix
reaches the pivot only after a retry, so it claims no total failure. `verdict` measures
these only in search mode, and only when every ordinary candidate ended without a fit,
the total budget was not spent and no run was cut short.

**Masked IDA fallback (T15).** `analyse` stops at the first EDA. If every candidate
then ends without a fit (and the budget allows), `verdict.masked_candidates` calls
`analyse(automaton, ida_only=True)` and measures the IDA candidates it yields; the
predicted degree then comes from that IDA analysis.

### 5.7 Decision procedure (`verdict.py`)

`decide(pattern, flags="", mode="search") -> Verdict`. `flags` and `mode` are assumed
valid (the command line checks them). A `Verdict` holds `pattern`, `mode`, `flags`,
`outcome`, `reason`, `degree`, `predicted_degree`, `growth_ratio`, `candidate`,
`measurements` (a tuple of `Point`), `note` and `error`; fields that do not apply are
`None` (`measurements` is empty).

```
parse                          -> REJECTED (error) on PatternError
compile the exact program      -> REJECTED (error) on TooLarge
analysis program, T, ambiguity, atoms
                               -> UNPROVEN, reason "analysis budget", on a limit
if T is finitely ambiguous:
    K = most_paths(T, atoms, MAX_LINEAR_PATHS)
                               -> UNPROVEN, "analysis budget", on a limit
    K is None                  -> UNPROVEN, "too many paths"
    otherwise                  -> LINEAR
candidates                     -> UNPROVEN, "analysis budget", on a limit
no candidates                  -> UNPROVEN, "no witness"
measure the candidates in order with one StepBudget, until all are measured or the
total runs out (a measurement's out_of_total)
a polynomial measurement whose last point is no longer than widened_bound (when a loop
was widened) counts as not confirmed, "measurement budget"
any exponential                -> EXPONENTIAL: the highest ratio, first on a tie
any polynomial                 -> POLYNOMIAL: the highest degree, capped at
                                  predicted_degree, first on a tie
otherwise                      -> UNPROVEN, "measurement budget" if any measurement
                                  has that reason, else "no witness"
```

- `degree` and `growth_ratio` come from the chosen measurement; `measurements` are its
  points. `predicted_degree` is `ambiguity.degree + 1` when `T` is polynomial
  ([04-theory.md](04-theory.md) section 9), else `None`, on `POLYNOMIAL` and on
  `UNPROVEN` after measuring. A `POLYNOMIAL` verdict's `degree` is the measured degree
  capped at `predicted_degree`; if the measured (uncapped) degree differs from the
  predicted one, `note` says so.
- `program.widened_bound(tree)` is the largest count a widened counted loop stands for
  (its maximum, or its minimum plus one if unbounded), or `None`.
- An `UNPROVEN` verdict after measuring carries the first candidate and its points.
- Order of the stop conditions: a pattern error before a size error before an analysis
  limit, so the same pattern always ends the same way.
- `MAX_LINEAR_PATHS` is the T7 rule: a finitely ambiguous `T` can still have so many
  paths on one string that the matcher's constant is huge (`(?:a?){30}a{30}`). `LINEAR`
  is a proof of `C * (n + 1)` with `C` at most `MAX_LINEAR_PATHS` times the work per
  path step, and patterns above it are `UNPROVEN` with reason `too many paths`.

### 5.8 Host confirmation (`confirm.py`)

Starts `sys.executable -I -c <small script>` with the pattern, flags, mode and attack
string passed as arguments, and a timeout. The child prints elapsed seconds. Arguments
are passed as an argument list, never through a shell. Classification follows
[04-theory.md](04-theory.md) section 10.

### 5.9 Scanner (`scan.py`)

- `os.walk` with the skip list, sorted for determinism. Symbolic links to directories
  are not followed.
- Files are read as bytes, decoded with `tokenize.open` rules (PEP 263 encoding
  declarations honoured).
- `ast.parse` with `SyntaxError`, `ValueError` and `RecursionError` caught and reported
  per file.
- An `ast.NodeVisitor` collects call sites. The walk over the tree is iterative.
- Flags are read from constant expressions over `re.X` names and `|`.

### 5.10 Command input

`pattern_input.read_pattern(stream, one_line=False)` takes a buffered binary stream.
Files and standard input preserve embedded newlines. At the prompt, one request
ends at LF and EOF before the first byte returns `None`. Empty input elsewhere
means the empty pattern. In both cases the longest valid encoding plus CRLF
fits in `4 * MAX_PATTERN_LENGTH + 2` bytes. A larger read stops after one extra
byte, before decoding a possibly incomplete UTF-8 character. An `InputTooLarge`
error carries the decoded pattern only if the reader received it in full.

### 5.11 Reports

Both renderers take a result as data. Only the text renderer adds separators
to numbers and escapes the display text. The JSON renderer preserves numbers
and raw strings, leaving escaping to the standard library. In schema 1 the
`confirmation` key is always present, with a null value when unused. The
explanation uses the supplied reason and note. A result with neither has
no explanation. No source locations are inferred from the pattern.

The M5 formatter currently emits no generated inputs. Its `witness` field
is null. The full report specified in the product spec remains incomplete.

## 6. Design decisions

### 6.1 Why write a parser when `re` already has one

CPython's parser lives in a private module that was renamed in 3.11 and whose output
format is not stable. Depending on it would tie Sisyphus to interpreter internals across
six versions, and would give no control over error positions or over naming unsupported
constructs. Writing the parser also makes `re.compile` available as a fully independent
oracle for the tests, which is worth more in this lane than the saved effort.

### 6.2 Why a reference matcher instead of timing `re`

Seconds are noisy and machine-dependent. A test that asserts on seconds is flaky, and a
verdict that depends on them is not reproducible. Steps are exact. Timing the real
engine is still offered, as confirmation, where noise does not affect the verdict.

### 6.3 Counted repeats in the analysis

`x{m,n}` has no finite-control form without copying `x`. The analysis program writes a
counted repeat out as copies while the total number of copies stays at or below 64, and
otherwise widens it to `x*` (or `x+` when `m >= 1`) if `x` cannot match the empty
string (section 4.3). Widening only adds paths ([04-theory.md](04-theory.md) section
7), so `LINEAR` stays sound. When `x` can match the empty string, widening could drop
paths, so analysis stops with the reason "analysis budget" instead. The exact program
keeps the counter, so measurements are exact.

### 6.4 Why three outcomes and not two

A two-way answer forces a tool to guess in the cases it cannot settle. In a lane judged
on correctness under hostile input, a wrong `LINEAR` or a false alarm costs more than an
honest `UNPROVEN`. The rate of `UNPROVEN` on the corpus is published.

### 6.5 Why no fix suggestions

A suggested rewrite is a claim that the rewrite is equivalent and safe. Proving
equivalence of regexes is out of scope, so the claim would be untested. The "why" block
points at the two overlapping parts of the pattern, which is a fact the analysis
actually established.

### 6.6 Why `unittest`

It is in the standard library, so the one test command works on a fresh clone with
nothing installed. `python -m unittest` discovers `tests/` from the repository root.

## 7. Performance targets

Not contest requirements, but a slow tool reads as a broken one.

| Operation | Target on a laptop |
|---|---|
| `check` on a typical pattern (under 50 characters) | Under 0.3 s including interpreter start |
| `check` worst case within limits | Under 10 s |
| First use of `\w`, `\d` or `\s` (builds Unicode tables) | Under 1 s, once per run |
| Default test suite | Under 90 s |
| `scan` on 1,000 Python files | Under 60 s |

If measurement dominates, the first lever is the per-run step budget, then the number of
candidates.

## 8. Coding conventions

- `from __future__ import annotations` at the top of every module, except
  `sisyphus/__main__.py`, which holds only the Python version check, and the empty
  `tests/__init__.py`.
- Type hints on all public functions. No run-time type checking.
- No global mutable state except the lazy Unicode-table cache.
- Errors are subclasses of one base, `SisyphusError`. `cli.py` is the only place that
  turns them into messages and exit codes. Any other exception reaching `cli.py` is a
  bug: it is caught at the top level, reported as `internal error` with a request to
  file an issue, and exits with code 70. A test asserts that the fuzzer never reaches
  this path.
- Comments explain why. A comment that restates the line below it is deleted.
- Names say what a thing is: `iteration_start`, not `ls`.
