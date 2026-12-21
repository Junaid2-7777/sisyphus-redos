# Theory

Why Sisyphus's answers are right, and exactly how far each claim reaches. Written to be
read top to bottom by someone who has not studied automata theory. It doubles as the
study guide for rule R7: someone on the team must be able to explain every part.

References in square brackets are listed in section 12.

## 1. How a backtracking matcher spends its time

A backtracking matcher walks the pattern and the input together. Wherever the pattern
offers a choice (take another loop round or leave the loop, left alternative or right),
it takes the preferred option and remembers the other. When it gets stuck, it returns to
the most recent remembered choice and tries the other option.

Each complete sequence of choices is a **path**. If the input matches, the matcher stops
at the first path that succeeds. If the input does not match, the matcher has to try
**every** path before it can say no. So the cost of a failing input is the number of
distinct paths the pattern allows on that input.

Example: `(a+)+$` on `aaaa!`. The `!` guarantees failure. Each `a` can either extend the
current inner round or begin a new outer round. Four characters, two options each: on the
order of 2^4 paths. Thirty characters: about a billion.

A **step** in this document is one instruction executed by the matcher. Steps are the
unit of cost. They are exact and repeatable, unlike seconds.

## 2. Two layers of truth

A claim like "this regex is exponential" needs an engine to be true about. Real engines
differ in small rules and carry special-case optimisations. So Sisyphus separates two
statements and never blurs them.

**Layer 1, the model.** Sisyphus contains its own backtracking matcher, the *reference
matcher*, which follows CPython's documented matching rules and counts steps. Verdicts
are statements about this matcher. They are exact: a proof for `LINEAR`, a measurement
for the rest.

**Layer 2, the machine in front of you.** With `--confirm`, Sisyphus runs the attack
string against the real `re` module of the running Python, with a timeout, and reports
what happened.

What ties the layers together:

- The reference matcher's **match results** (whether it matched, and where) are tested
  against CPython's `re` across the corpus and the fuzzer.
- Its **path counts** cannot be compared directly, because `re` does not expose a step
  counter. They are corroborated by timing experiments on patterns chosen to separate
  one rule from another. See [10-experiments.md](10-experiments.md).
- The CI matrix runs `--confirm` on the incident corpus on every supported Python
  version and records the result.

This is the honest position: Layer 1 is proven and exhaustively tested. Layer 2 is
measured on demand. Where they disagree, the output says so.

## 3. The program

The pattern is compiled to a small instruction set (full list in
[05-architecture.md](05-architecture.md) section 4):

| Instruction | Effect |
|---|---|
| `CHAR set` | Consume one character belonging to `set`, or fail |
| `SPLIT a, b` | A choice: continue at `a`, remember `b` |
| `JMP a` | Continue at `a` |
| `LOOP_CHECK` | A loop's choice: run another iteration or leave, by the loop's minimum, maximum and greediness |
| `ASSERT kind` | Check a zero-width condition such as start of string, or fail |
| `LOOP_INIT`, `LOOP_ITER` | Bookkeeping for loops, including the empty-iteration rule below |
| `SAVE k` | Record a group boundary |
| `MATCH` | Success |

Only `CHAR` consumes input. Everything between two `CHAR` instructions is bookkeeping
that happens at one input position. Call such a stretch an **ε-path** (epsilon path): a
route through the program from just after one `CHAR` to the next `CHAR` or to `MATCH`,
consuming nothing.

### 3.1 The empty-iteration rule

A loop whose body can match the empty string, such as the outer loop in `(a*)*`, could
spin forever without consuming anything. Every engine has a rule to stop this, and the
rules differ. The rule changes the number of paths, so it must be modelled exactly.

CPython's rule, as its engine states it and as our experiments bear out:

> Once a loop has run its minimum number of iterations, it may not start a new
> iteration at the input position where its previous such iteration started.

The source is the `MAX_UNTIL` (greedy) and `MIN_UNTIL` (lazy) operators in CPython's
`sre_lib.h` ([3.14.0](https://github.com/python/cpython/blob/v3.14.0/Modules/_sre/sre_lib.h), [3.9.0](https://github.com/python/cpython/blob/v3.9.0/Modules/sre_lib.h)). Both compare the position with the loop's
`last_ptr` only once the count has reached the minimum, and set `last_ptr` only when
starting such an iteration. `REPEAT`, which starts each activation of the loop, resets
`last_ptr`, so a loop entered afresh, for example in the next iteration of an outer
loop, has no previous iteration.

Consequences:

- The **first** empty iteration is allowed. `(a*)*` on `b` completes one empty round:
  `re` reports group 1 as `''`, not as unset. (Measured.)
- A second empty iteration at the same position is refused, and the matcher moves on to
  what follows the loop.
- So at a position where the body matches empty, there are **two** ways to get past the
  loop: skip it, or do one empty round and then leave. Put that inside another loop and
  it doubles per character: `(x(a*)*)*$` is exponential on `xxxx...!` in CPython, while
  `(xa*)*$` is linear. (Both measured.)

ECMAScript's rule is different (an empty iteration fails outright), which is one reason
Sisyphus claims results for Python's dialect only.

Iterations below a loop's minimum count are exempt from the rule: `(a*){3}` must run its
body three times even if each is empty. They also do not count as "the previous
iteration": only an iteration beyond the minimum records where it started. So `(a*)+`
at a position with no `a` runs its mandatory empty iteration, then may still run one
optional empty iteration. That is why `(x(a*)+)*$` is exponential, like `(x(a*)*)*$`
(both measured, [10-experiments.md](10-experiments.md) section 5.2).

## 4. From program to automaton

Define a finite automaton `T` that describes every path the matcher can take.

- **States.** One state for each way of arriving at a `CHAR` instruction, plus a notional `START`
  state for the program start. (The implementation keeps no `START` state: `T`'s
  `initial` list holds the states the program start reaches by an ε-path, one entry per
  ε-path, and `initial_accepts` the accepts from it; [05-architecture.md](05-architecture.md)
  section 4.4.) "Way of arriving" matters: if two different ε-paths lead from the same place to
  the same `CHAR`, they are two different matcher paths, so they must be two different
  states. (Section 5.2 of [05-architecture.md](05-architecture.md) gives the exact
  construction.)
- **Transitions.** From state `p` there is a transition to state `r` on character `c`
  when: `c` is in the set of `p`'s `CHAR`, and `r` is reached by a valid ε-path from
  just after `p`'s `CHAR`. "Valid" means the path respects the empty-iteration rule and
  its assertions are satisfiable.
- **No acceptance condition.** Every state counts. The matcher explores a path whether
  or not it can eventually succeed, so dead ends are not removed.

By construction: **the paths of `T` on a string `u` are exactly the partial paths the
reference matcher can be on after consuming `u`**, one to one.

In `search` mode, `T` gets one extra state that consumes any character and loops to
itself. It models the engine giving up at one start position and retrying at the next.

Two simplifications are made, both on the safe side (section 7):

- A counted repeat is written out as copies of its body, up to a total of 64 copies.
  Beyond that it is widened to an unbounded loop, but only if its body cannot match
  the empty string; otherwise the analysis stops and the answer is `UNPROVEN`.
- `$` is treated as "end of string, or before any newline".

## 5. Ambiguity

For a string `u`, let `paths(u)` be the number of distinct paths of `T` labelled `u`
from `START`. Three things can happen as `u` gets longer, and classical results
[WS91] say exactly when each does.

| Class | Growth of the worst case | Criterion on `T` |
|---|---|---|
| Finite | Bounded by a constant | Neither criterion below holds |
| Polynomial | Like `n^d` for some `d >= 1` | **IDA** holds, EDA does not |
| Exponential | Like `2^(n/k)` | **EDA** holds |

**EDA** (exponential degree of ambiguity): there is a state `q` and a non-empty string
`w` with two different paths from `q` back to `q`, both labelled `w`.

Reading `w` once doubles the number of paths through `q`. Reading it `n` times gives 2^n.
`(a+)+`: after an `a`, "stay in the inner loop" and "start a new outer round" both lead
back to the same place on the next `a`.

**IDA** (infinite degree of ambiguity): there are two different states `p` and `q` and a
non-empty string `w` with a path `p` to `p`, a path `p` to `q`, and a path `q` to `q`,
all labelled `w`.

Reading `w` `n` times, a path can cross from `p` to `q` at any of `n` moments, giving
about `n` paths. `a*a*`: `p` is the first loop, `q` the second, and the crossing point
is where the first loop hands over.

EDA implies IDA. So "no IDA" alone means finite ambiguity.

**Degree.** When IDA holds without EDA, the degree `d` is the largest number of IDA
crossings that can be chained one after another, each on its own stretch of input
[WS91]. `a*a*a*` has two chained crossings, `d = 2`. The crossings need not share a
loop: one only has to be able to reach the next. `a*a*b*b*` also has `d = 2`, with
`(n + 1)^2` paths on `a^n b^n`.

### 5.1 How the criteria are tested

Both tests are searches in product graphs, following [WS91] and [AMR08].

**Pair product `T x T`.** Nodes are pairs of states. There is an edge from `(p, p')` to
`(r, r')` when `p` goes to `r` and `p'` goes to `r'` on some common character. A walk in
this graph is two paths of `T` reading the same string.

*EDA holds exactly when some strongly connected component of the pair product contains
both a diagonal node `(q, q)` and an off-diagonal node `(p, p')` with `p != p'`.*
Starting together at `q`, the two paths separate, then rejoin at `q`: two different
paths `q` to `q` on the same string.

**Triple product `T x T x T`.** Same idea with three paths at once.

*IDA holds exactly when, for some `p != q`, the node `(p, q, q)` is reachable from
`(p, p, q)`.* The first path goes `p` to `p`, the second `p` to `q`, the third `q` to
`q`, all reading the same string.

Only states that lie on a cycle of `T` can serve as `p` or `q`, which keeps the search
small in practice. Both searches are capped ([02-product-spec.md](02-product-spec.md)
section 9). Hitting a cap gives `UNPROVEN`, never `LINEAR`.

## 6. The LINEAR proof

**Claim.** If IDA does not hold for `T`, then for every input `u` the reference matcher
takes at most `C * (|u| + 1)` steps, where `C` depends only on the pattern.

**Argument.**

1. No IDA means `T` is finitely ambiguous: there is a constant `K` with
   `paths(v) <= K` for every string `v` [WS91]. The theorem is stated for automata where
   every state is both reachable and able to reach acceptance. In `T` every reachable
   state counts as accepting, so the condition holds once unreachable states are dropped.
2. The matcher's work on `u` is a depth-first walk over the tree of partial paths. The
   nodes at depth `i` of that tree are the paths labelled with the first `i` characters
   of `u`. There are at most `K` of them.
3. At each node the matcher executes one `CHAR` and then explores ε-paths. The number of
   ε-paths from any point is finite and bounded by a constant `E` that depends only on
   the program, because the empty-iteration rule cuts every ε-cycle.
4. Each ε-path is at most `|program|` instructions long.
5. Total steps are at most `K * E * |program| * (|u| + 1)`.

In `search` mode the retry-at-every-position behaviour is part of `T` (the extra state),
so the claim covers it. A pattern is `LINEAR` in `search` mode only if retrying from
every position is also cheap.

Early success only reduces the work, so the bound holds for matching inputs too.

**What the proof depends on, and how each dependency is tested:**

| Dependency | Test |
|---|---|
| `T` really contains every path of the reference matcher | Property test: for random patterns and inputs, count the matcher's partial paths directly and compare with `paths(u)` computed on `T` |
| The IDA test is implemented correctly | Hand-built automata with known answers, plus cross-check against brute-force path counting on small cases |
| The simplifications only add paths | Section 7, each with its own test |
| The bound is real | For every `LINEAR` verdict in the fuzzer, pump every loop of the pattern and check that steps at 4x the length are at most about 4x the steps |

## 7. Why over-approximating is safe

Sisyphus sometimes analyses an automaton `T'` that allows more than the real `T`. This is
sound for `LINEAR` as long as every real path maps to its own distinct path in `T'`:

- If `T'` has no IDA, its path counts are bounded, so the real ones are too.
- If `T'` has IDA or EDA that the real pattern lacks, nothing false is reported, because
  positive verdicts are never issued from structure alone. They are measured on the
  exact reference matcher (section 9). The worst outcome is `UNPROVEN`.

So the rule throughout the design is: **over-approximate, then measure.**

| Simplification | Why every real path keeps a distinct image |
|---|---|
| `x{m,n}` over the copy budget, with `x` unable to match the empty string, is analysed as `x*` (`m = 0`) or `x+` (`m >= 1`) | Every round consumes a character, so the empty-iteration rule never refuses one, and every choice the real loop makes is still open. A real path does some number of rounds; the loop can do the same number. If `x` can match the empty string this fails: `(?:a?){100}` reads one `a` in 100 ways, `(?:a?)*` in one. So the analysis stops there instead |
| `$` analysed as "end, or before any `\n`" | Only adds places where a path may continue |
| A character set replaced by a larger one | Only adds transitions |

The reference matcher itself makes none of these simplifications. It uses real counters
and the exact `$` rule.

## 8. From ambiguity to an attack

Ambiguity in `T` means many paths exist. For them to cost anything, the matcher must be
forced to walk them. That requires more than the pump.

**An attack string has three parts:**

- **prefix `x`**: gets the matcher to the ambiguous state.
- **pump `w`**, repeated `n` times: multiplies the paths.
- **suffix `y`**: makes the paths fail, so the matcher cannot stop early.

For polynomial cases with chained crossings there can be several pumps with **bridges**
between them: `x w1^n b1 w2^n b2 ... y`.

**Why the suffix matters.** `(a+)+` with no `$` has the same EDA as `(a+)+$`. But in
`search` mode it is linear: the very first path succeeds as soon as it has consumed an
`a`. Measured on CPython 3.14.7: flat at 0.1 ms regardless of length
([10-experiments.md](10-experiments.md)). A checker that looks only at shape reports a
false alarm here. Sisyphus does not, because no suffix makes the measured cost grow.

**Why priorities matter.** The matcher explores paths in priority order and stops at the
first success. A blow-up happens when the expensive paths are tried *before* a
successful one, or when nothing succeeds. `(a+)+b|a*c` on `aaaa...c` **matches**, yet is
exponential, because the left alternative burns through all its paths before the right
one is tried. (Measured: 0.9 ms, 9 ms, 154 ms at 14, 18, 22 characters.)

Modelling priorities exactly is possible [WMBW16] but adds a great deal of machinery.
Sisyphus takes a simpler route with the same guarantee of no false positives:

1. Build candidate attack strings from the ambiguity witnesses (section 5.1 gives the
   pump, a shortest-path search gives the prefix).
2. Look for a suffix after which **nothing** can match. This is a search over sets of
   states of `T`: find a string that, from every state the pump can leave the matcher
   in, never passes an accepting point. If one exists, total failure is guaranteed.
3. If total failure is impossible, try suffixes that kill only the pumped states, which
   covers the `(a+)+b|a*c` situation.
4. **Measure every candidate** on the reference matcher (section 9). A candidate that
   does not show the growth is discarded.

If no candidate survives, the outcome is `UNPROVEN`: the structure is ambiguous, and we
could not make it hurt, and we could not prove it cannot.

A planned refinement, if time allows, shrinks `UNPROVEN` for the commonest harmless
case: when every state in the ambiguous region can reach success without consuming
anything further, as in unanchored `(a+)+`. The argument that this is safe must be
written down and tested before the verdict is allowed to say `LINEAR`. Until then such
patterns stay `UNPROVEN`. This is recorded as an open decision in
[12-open-questions.md](12-open-questions.md).

## 9. Measurement rules

Measurement turns a candidate into a verdict. The rules are fixed and deterministic.
`s(n)` is the reference matcher's step count on the attack string with `n` pumps.

**Exponential.** Requires both:

- the structural EDA finding for this candidate, and
- at least six consecutive values of `n` within the step budget, where each ratio
  `s(n+1) / s(n)` is at least 1.5 and the geometric mean of the last five ratios is at
  least 1.9, and the last of the six is at least 1000 steps, so that small counts do
  not decide it, and
- the ratios have settled: the last ratio is at least 1.9 and within 5% of the one
  before it. The pump counts tried are `1` to `40`: a series that keeps a ratio of
  1.5 passes the per-run budget well before 40 (`1.5^40` is about 11 million).

Theory predicts the ratio tends to 2 or more per pump. The thresholds leave room for
lower-order terms at small `n`. The EDA finding alone does not keep polynomials out: `T`
over-approximates, and an EDA the exact program cannot reach leaves only polynomial
growth. `[ab]*[ab]*[ab]*$\n(?:b|b)*c` has an EDA in `T`, but the `(?:b|b)*` loop is
never reached after a `$` that needs the newline last; its counts grow about as `L^4`,
with ratios 3.69, 2.67, 2.19, 1.92, 1.75 at `n = 2..7`, which pass the first three
conditions. That is why the ratios must settle. A polynomial's ratio between successive
pumps, `((L + p) / L)^k` for a pump of length `p`, keeps falling, and one of at least
1.9 that changes by at most 5% needs `L` and `k` so large that the run is far over the
per-run step budget (found by the M4 review, 19 December 2026).

**Stopped before any slope.** A series the per-run budget stops before it has two
points to compare (for example under `--max-steps 1`) ends with the reason
`measurement budget`, not `no witness`: it says nothing about growth either way.

**Steep exponential.** An EDA pump reads both cycles of the finding, so some series
grow about 9x per pump (`(a|a|a)+$`, `(\d+|\w+)+$`) and the per-run budget stops them
after three or four points, before the six above. When the per-run budget (not the
total) stopped the series, it is also exponential if, among its last six points, there
are at least three, every ratio is at least 1.9, the last two ratios agree within 5%
and the last point has at least 1000 steps (open question T14, decided (b) by the owner
on 19 December 2026). The settling argument above keeps polynomials out here too: with
every ratio at least 1.9 and the last two within 5%, a pure power `L^k` would need far
more steps than one run may take. `(a|a|a|a)+$` still ends `UNPROVEN`: its three points
have ratios 17.1 and 16.1, 6% apart.

**Polynomial.** Grows `n` by a factor of about `sqrt(2)`: `n = 1`, then
`max(n + 1, ceil(sqrt(2) * n))`, giving 1, 2, 3, 5, 8, 12, 17, ..., while inside the
budget. Doubling was the first plan, but inside a per-run budget of 500,000 steps it
gives too few points for degree 4 and up: `a*a*a*a*$` reaches only three points over 1000
steps, with slopes 3.04 and 3.76 (measured 19 December 2026).

- The local slope between two points is `log(s_b / s_a) / log(L_b / L_a)`, where `L` is
  the attack string's length. Using the length instead of `n` takes the prefix and
  suffix into account, which makes the slopes settle sooner: for `a*a*a*a*$` the last
  three slopes are 3.67, 4.00 and 4.24 by length, against 3.17, 3.63 and 3.97 by `n`.
- Requires at least three points with `s >= 1000`, the last two slopes within 0.3 of
  each other, and the last slope at least 1.6.
- The reported degree is the last slope rounded to the nearest integer, halves up, but
  never more than the predicted `d + 1` below, which bounds it. A measured slope above
  the bound is a series that has not settled within the budget: `(?:a|b){76,}a*c` in
  `match` mode has slopes 2.82 and 2.52 that would round to 3, while its counts grow as
  `(L - 76)^2` and CPython's times quadruple per doubling. The verdict's note keeps the
  rounded slope.
- If the analysis program widened a counted loop (architecture section 5.2), a
  polynomial fit counts only when its series reached past the loop's bound. Below the
  bound the exact program can grow faster than it does above it: `a+a{0,1000}b` is
  quadratic up to length 1000 and linear after, and the budget stops the series near
  length 421. Such a candidate is not confirmed, with reason `measurement budget`.
- The ratio reported for an exponential is the geometric mean of the last five ratios.

These thresholds are the starting values of open question T6, plus the settling rule,
the degree bound and the widened-loop rule added after the M4 review. Each has a
just-inside and a just-outside test, or a regression test with the pattern that showed
the problem.

Expected degree from theory: `d + 1`, where `d` is the chain length from section 5. The
`+ 1` is the walk itself: `n` characters, each with about `n^d` live paths. Measured
checks so far: `\s+$` in `search` mode has `d = 1` and times quadruple on doubling;
`.*.*=.*` has `d = 2` and times go up eightfold on doubling.

If the measured degree and the predicted degree disagree, the verdict reports the
**measured** one and adds a note. The prediction is an upper bound for a failing
attack: the deepest chain can need characters that make the string match. `.*.*=.*` in
`search` mode has a chain of `d = 3` (the third `.*` is reached only through `=`), so
theory predicts 4, but a string with `=` in it matches, and the attack without `=`
measures degree 3. The test suite treats a measured degree *above* the prediction as a
failure to investigate; one below it is recorded in the corpus with its note.

**Budget.** Each run stops at the per-run step limit. All runs for one pattern share a
total limit. A candidate that cannot produce enough points inside the budget is not
confirmed. That is `UNPROVEN` with reason `measurement budget` when the total ran out,
or when the per-run limit stopped a polynomial series whose last slope was already at
least 1.6: the steps were growing faster than linearly, but not for long enough to fit.
A series that stops with a smaller slope shows no growth.

## 10. Confirming on the real engine

`--confirm` runs each attack length in a **child process** with a timeout, because
CPython's `re` cannot be interrupted from inside the same process.

- Lengths start small and grow until a run exceeds 50 ms, then four more points are
  taken, each with a 5 second timeout.
- `reproduced: yes` requires the same shape as section 9 in wall-clock time: for
  exponential, each added pump multiplies time by at least 1.5 across three intervals,
  or a timeout follows a run above 0.5 s. For polynomial, doubling the length multiplies
  time by at least 3.
- Timing is noisy. Confirmation is therefore reported as a measurement with its raw
  numbers, and it never changes the verdict.

## 11. Known limits of the theory as applied

Stated in the README. Each is a consequence of the model, not a bug.

1. **Verdicts are about backtracking matchers with CPython's rules.** Engines that do not
   backtrack (RE2, Rust's `regex`, Go's `regexp`) are immune by design. Engines with
   memoisation or other rules may differ.
2. **`UNPROVEN` exists.** Priority effects can hide or expose a blow-up in ways the
   structural analysis does not capture. Sisyphus reports this instead of guessing.
3. **The degree is measured.** For some patterns the single-pump attack string
   underestimates the true worst-case degree. The reported class (polynomial, at least
   degree `k`) is still true.
4. **The constant matters in practice.** A quadratic regex needs tens of thousands of
   characters to hurt. An exponential one needs about thirty. The output shows the
   numbers so the reader can judge.
5. **Unsupported constructs are a hard boundary.** Backreferences make matching
   NP-hard in general. Nothing in this document applies to them.

## 12. References

To be checked against the primary sources before being cited in the README.

- **[WS91]** A. Weber and H. Seidl. "On the degree of ambiguity of finite automata."
  *Theoretical Computer Science* 88(2), 1991. Source of the EDA and IDA criteria and the
  degree characterisation.
- **[AMR08]** C. Allauzen, M. Mohri and A. Rastogi. "General algorithms for testing the
  ambiguity of finite automata." *Developments in Language Theory*, 2008. Product-based
  tests for finite, polynomial and exponential ambiguity.
- **[WMBW16]** N. Weideman, B. van der Merwe, M. Berglund and B. Watson. "Analyzing
  matching time behavior of backtracking regular expression matchers by using ambiguity
  of NFA." *CIAA*, 2016. Applies ambiguity to backtracking matchers with priorities. Its
  tool is RegexStaticAnalysis.
- **[WOHD17]** V. Wüstholz, O. Olivo, M. Heule and I. Dillig. "Static detection of DoS
  vulnerabilities in programs that use regular expressions." *TACAS*, 2017. Attack
  automata and the need for a failing suffix.
- **[SoK24]** "SoK: A literature and engineering review of regular expression denial of
  service." arXiv:2406.11618, 2024. Survey of detectors and their error rates.
