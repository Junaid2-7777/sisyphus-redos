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
  pyproject.toml            # metadata only: name, version, python >= 3.9, no dependencies
  sisyphus/
    __init__.py             # version, public function check()
    __main__.py             # python -m sisyphus
    cli.py                  # argument parsing, commands, exit codes, prompt
    errors.py               # error types and caret rendering
    charset.py              # sets of code points as sorted intervals
    syntax.py               # tree node types
    parser.py               # pattern text -> tree
    program.py              # tree -> instructions
    matcher.py              # reference backtracking matcher with step counter
    automaton.py            # instructions -> automaton T
    ambiguity.py            # EDA and IDA tests on T
    witness.py              # prefix, pump, suffix construction
    measure.py              # growth measurement and classification
    confirm.py              # run the attack on the host re in a child process
    verdict.py              # result types, the decision procedure, JSON
    report.py               # text rendering
    scan.py                 # find regexes in Python source
    limits.py               # every limit as a named constant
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
| `CharSet.of(chars)`, `CharSet.range(lo, hi)`, `CharSet.ANY`, `CharSet.EMPTY` | Constructors |
| `union`, `intersect`, `negate` | Linear merges. `negate` is over `0..0x10FFFF` |
| `contains(code_point)` | Binary search |
| `is_empty()` | |
| `sample()` | A representative character, preferring `a-z`, then other letters and digits, then printable ASCII, then the lowest code point. Deterministic |
| `DIGIT`, `SPACE`, `WORD` and ASCII variants | Built lazily on first use from `str.isdecimal`, `str.isspace`, `str.isalnum` plus `_`, scanning all code points once, then cached |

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

`build_program(parsed: ParsedPattern) -> Program`. A `Program` holds `instructions`, a
tuple of plain tuples whose first element is the opcode string, plus `group_count`,
`loop_count` and `word`, the `CharSet` that `\b` and `\B` treat as word characters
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
started and where `MATCH` was reached. Counted repeats are not unrolled, so `a{1000}`
is the same size as `a*`. A program longer than `MAX_PROGRAM_SIZE` instructions raises
`TooLarge` naming the program size.

Compilation is iterative, driven by an explicit work stack, so nesting depth cannot
overflow the interpreter stack.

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

Input: the analysis program. Output: automaton `T` as defined in
[04-theory.md](04-theory.md) section 4.

**ε-path enumeration.** From a starting point (program start, or the instruction after a
`CHAR`), a depth-first walk over non-consuming instructions carrying:

- `started`: the set of loop ids whose current iteration began at this position.
- `prev_req`, `next_req`: constraints collected from assertions on the previous and next
  character. Each is a character set, plus flags for "start of string" and "end of
  string".

Handling per instruction:

| Instruction | Action |
|---|---|
| `SPLIT a, b` | Walk `a`, then `b` |
| `JMP a` | Continue at `a` |
| `SAVE` | Continue |
| `LOOP_INIT L` | Remove `L` from `started`, continue |
| `LOOP_CHECK` | In the analysis program counts are already expanded, so this is a `SPLIT` in the stated priority order |
| `LOOP_ITER L` | If the loop is past its minimum and `L` is in `started`: this branch is dead. Otherwise add `L` to `started` and continue |
| `ASSERT kind` | Intersect the constraints. If they become unsatisfiable: dead |
| `CHAR set` | Emit an arrival: (instruction, `set` intersected with `next_req`, `prev_req`) |
| `MATCH` | Emit an accept marker with its constraints |

The walk terminates because a loop can add itself to `started` only once per
activation, and a fresh activation requires passing `LOOP_INIT`, which sits outside the
loop it initialises.

The number of ε-paths from any point is capped. Exceeding the cap is `too large`.

**States.** A state is `(instruction, effective charset, copy number)`.

- `effective charset` is the `CHAR` set narrowed by any look-ahead constraint on the
  path that led here.
- `copy number` distinguishes several ε-paths that arrive at the same instruction with
  the same effective set **from the same source**. If the largest such multiplicity for
  a target is `m`, the target gets copies `1..m`. A source with `k <= m` paths to it
  connects to copies `1..k`.

Copies are what preserve path multiplicity. In `(a+)+`, the instruction `CHAR a` is
reachable from itself by two ε-paths, so it gets two copies, and the pair
`(copy 1, copy 2)` is the off-diagonal node that reveals EDA.

**Transitions.** `p -> r` with label `charset(p)` intersected with the `prev_req` of the
ε-path. An empty label means no transition.

**Accept information per state**, used only for suffix search:
`accepts_anywhere` (an ε-path reaches `MATCH` with no end-of-string requirement) and
`accepts_at_end`.

**Search mode.** One extra state `RETRY` with the set `ANY`, reachable from `START`
after the pattern's own start paths (lower priority), and looping to itself and to the
pattern's start paths.

**Reachability.** States not reachable from `START` are dropped. Nothing else is removed.

### 5.3 Ambiguity tests (`ambiguity.py`)

All graph algorithms are iterative.

**Step 0: cycles of `T`.** Tarjan's algorithm for strongly connected components. A state
is *cyclic* if its component has an edge inside it. If no state is cyclic, the pattern
is `LINEAR` immediately (bounded input, bounded paths).

**Step 1: IDA.** For each ordered pair of cyclic states `p != q` where `q` is reachable
from `p`:

- Search the triple product from `(p, p, q)` for `(p, q, q)`.
- Prune: the first component must stay inside the component of `p`, the third inside the
  component of `q`.
- An edge exists when the three transition labels have a common character.
- Share visited sets across pairs with the same pair of components where possible.

No pair found: **no IDA: `LINEAR`**. This is the proof path.

Each pair found is recorded with the label sequence along the triple-product path.

**Step 2: EDA.** Build the pair product restricted to pairs inside the same component
of `T`, lazily from diagonal nodes. Run Tarjan. Any component containing a diagonal node
and an off-diagonal node is an EDA finding. Record a cycle through both.

**Step 3: degree.** For polynomial findings, build a graph whose nodes are components of
`T` and whose edges are IDA pairs between them. The longest chain gives `d`. The
predicted step exponent is `d + 1`.

Budgets on explored product nodes are checked inside every loop. Exceeding one ends
analysis with reason `analysis budget`.

### 5.4 Witness construction (`witness.py`)

For each finding, build a candidate `(prefix, pumps, bridges, suffix)`.

- **Pump.** Walk the recorded product path and pick `sample()` from each label
  intersection.
- **Prefix.** Breadth-first search in `T` from `START` to the pivot state, preferring
  paths that do not pass an `accepts_anywhere` state.
- **Suffix.** Compute the set of states the matcher can be in after the prefix and any
  number of pumps: iterate the subset until it repeats, and take the union. Then
  breadth-first search over subsets for a string after which no state is accepting and
  none was `accepts_anywhere` along the way. The alphabet for this search is one sample
  character from each atom of the partition induced by the character sets in `T`, plus
  the empty suffix. The search is capped.
- **Fallback suffixes** when total failure is impossible: suffixes that kill the pumped
  component only, and the empty suffix.
- **Bridges** (tier 2): for chained polynomial findings, shortest strings connecting one
  pump's end state to the next pump's start state.

Up to 20 candidates per pattern, ordered: EDA before IDA, shorter pumps first.

### 5.5 Measurement (`measure.py`)

Implements [04-theory.md](04-theory.md) section 9 exactly. Inputs: the exact program, a
candidate, the budgets. Output: the list of `(n, length, steps)` points and a
classification of `exponential(ratio)`, `polynomial(degree)` or `not confirmed(reason)`.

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
- The empty-iteration rule is in `LOOP_ITER` and nowhere else.

The matcher shares the compiled program with the analysis and nothing else. It does not
import `automaton`, `ambiguity`, `witness` or `measure`.

### 5.7 Decision procedure (`verdict.py`)

```
parse                      -> REJECTED on error
compile both programs      -> REJECTED: too large on limit
build T                    -> REJECTED: too large on limit
if no IDA:                    LINEAR
build candidates
measure candidates in order
if any is exponential:        EXPONENTIAL  (the one with the highest ratio)
elif any is polynomial:       POLYNOMIAL   (the one with the highest degree)
else:                         UNPROVEN     (reason: no witness / measurement budget)
analysis budget exceeded:     UNPROVEN     (reason: analysis budget)
```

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

`x{m,n}` has no finite-control form without copying `x`. The analysis program expands a
counted repeat into copies while the total number of copies stays at or below 64, and
otherwise replaces it with `x*` (or `x+` when `m >= 1`). Widening only adds paths
([04-theory.md](04-theory.md) section 7), so `LINEAR` stays sound. The exact program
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

- `from __future__ import annotations` at the top of every module.
- Type hints on all public functions. No run-time type checking.
- No global mutable state except the lazy Unicode-table cache.
- Errors are subclasses of one base, `SisyphusError`. `cli.py` is the only place that
  turns them into messages and exit codes. Any other exception reaching `cli.py` is a
  bug: it is caught at the top level, reported as `internal error` with a request to
  file an issue, and exits with code 70. A test asserts that the fuzzer never reaches
  this path.
- Comments explain why. A comment that restates the line below it is deleted.
- Names say what a thing is: `iteration_start`, not `ls`.
