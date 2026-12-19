# Experiments

Measurements taken during planning to check the assumptions the design rests on. These
are observations of CPython's real `re` module, not output from Sisyphus.

## 1. Setup

| | |
|---|---|
| Date | 18 December 2026, about 21:50 to 22:00 UTC |
| Interpreter | CPython 3.14.7 |
| Machine | Windows 11 laptop |
| Method | Each timing is one `re.search(pattern, pump * n + suffix)` in a fresh child process started with `-I`, timed with `time.perf_counter()` inside the child. The parent enforces a timeout |
| Precision | One run per point, so individual values are rough. The conclusions below rely only on growth across points, which is unambiguous in every case |

These were throwaway one-off commands; the timing scripts are not in the repository.
The growth classes are reproduced in reference-matcher step counts by
`tests/test_matcher_experiments.py` (M2), every row except `(a+)++$` and `(?>a+)+$`,
which use rejected syntax, and `(.*a){8}$`, which is beyond that module's step budget
(its docstring gives the reasons). The host timings are still to be re-created as
`tests/test_host_confirmation.py` so they can be reproduced on any machine.

## 2. Does CPython 3.14 still backtrack catastrophically?

Yes. Seconds for `n` repetitions of the pump followed by the suffix. Timeout 6 s.

| Pattern | Pump | Suffix | n=14 | n=18 | n=22 | n=26 | Reading |
|---|---|---|---|---|---|---|---|
| `(a+)+$` | `a` | `b` | 0.0027 | 0.0313 | 0.4609 | timeout | Exponential, about 2x per character |
| `(a\|a)*$` | `a` | `b` | 0.0038 | 0.0556 | 1.0563 | timeout | Exponential |
| `(a\|aa)+$` | `a` | `b` | 0.0005 | 0.0021 | 0.0117 | 0.0512 | Exponential, about 1.5x per character |
| `(a*)*$` | `a` | `b` | 0.0043 | 0.0457 | 0.7902 | timeout | Exponential |
| `^(\w+\s?)*$` | `a` | `!` | 0.0023 | 0.0255 | 0.5217 | timeout | Exponential |
| `(?:x+x+)+y` | `x` | `z` | 0.0007 | 0.0125 | 0.2268 | 4.0365 | Exponential |
| `^(a+)+$` | `a` | `b` | 0.0006 | 0.0132 | 0.1672 | 2.3729 | Exponential |
| `(?:a+)+$` | `a` | `b` | 0.0011 | 0.0178 | 0.2224 | 3.4443 | Exponential |
| `(.*a){8}$` | `a` | `b` | 0.0013 | 0.0138 | 0.0841 | 0.3651 | Steep polynomial |
| `a*a*a*a*$` | `a` | `b` | 0.0005 | 0.0006 | 0.0014 | 0.0039 | Polynomial, see section 3 |

**Conclusion.** The newest CPython has no general protection against catastrophic
backtracking. The problem Sisyphus addresses is current.

## 3. Polynomial cases at larger sizes

Timeout 8 s.

| Pattern | Pump | Suffix | n=200 | n=400 | n=800 | n=1600 | Reading |
|---|---|---|---|---|---|---|---|
| `\s+$` | space | `x` | 0.0003 | 0.0007 | 0.0027 | 0.0105 | About 4x per doubling: quadratic |
| `.*.*=.*` | `x` | none | 0.0014 | 0.0108 | 0.0888 | 0.7078 | About 8x per doubling: cubic |
| `a*a*a*a*$` | `a` | `b` | timeout | | | | Too steep to measure at these sizes |
| `(.*a){8}$` | `a` | `b` | timeout | | | | Same |

**Conclusions.**

- `\s+$` under `search` is quadratic. The pattern has a single loop and nothing
  ambiguous inside it. The cost comes entirely from `search` retrying at every start
  position. This confirms that match mode must be part of the model, and that the retry
  behaviour must be a state in the automaton.
- `.*.*=.*` under `search` is cubic. Theory predicts degree `d + 1` with `d = 2`: the
  retry state and the first `.*` form one crossing, the two `.*` form the second. The
  measurement agrees.
- The degree arithmetic in [04-theory.md](04-theory.md) section 9 holds on both cases
  tested.

## 4. Patterns that look dangerous and are not

| Pattern | Pump | Suffix | n=14 | n=18 | n=22 | n=26 | Reading |
|---|---|---|---|---|---|---|---|
| `(a+)+` | `a` | `b` | 0.0001 | 0.0001 | 0.0001 | 0.0001 | Flat |
| `(a+)++$` | `a` | `b` | 0.0001 | 0.0002 | 0.0001 | 0.0001 | Flat |
| `(?>a+)+$` | `a` | `b` | 0.0001 | 0.0001 | 0.0001 | 0.0001 | Flat |

**Conclusions.**

- `(a+)+` without an end anchor has the same nested-quantifier shape as `(a+)+$` and is
  harmless, because the first path succeeds immediately. A checker that reports on shape
  raises a false alarm here. This is the reason positive verdicts must be measured.
- Possessive quantifiers and atomic groups, available since Python 3.11, remove the
  blow-up. They are the standard fix, and they are why analysing them properly is on the
  tier 2 list.

## 5. The empty-iteration rule

How CPython treats a loop whose body can match nothing decides how many paths exist.

### 5.1 Match results

| Pattern | Input | Span | Groups | Reading |
|---|---|---|---|---|
| `(a*)*` | `b` | (0, 0) | `('',)` | The loop ran one empty iteration. Group 1 is set to the empty string, not left unset |
| `(a*)*` | `aab` | (0, 2) | `('',)` | After consuming `aa`, one more empty iteration ran |
| `(a\|)*` | `b` | (0, 0) | `('',)` | Same behaviour with an empty alternative |
| `(a*?)*` | `aa` | (0, 0) | `('',)` | Lazy inner, greedy outer: one empty iteration, then stop |
| `(a*)+` | `b` | (0, 0) | `('',)` | The mandatory first iteration is empty |
| `(a?)*?b` | `aab` | (0, 3) | `('a',)` | Lazy outer loop extends only as needed |
| `()*` | `x` | (0, 0) | `('',)` | One empty iteration |
| `(a*)*?` | `aa` | (0, 0) | `(None,)` | Lazy outer loop takes zero iterations, so the group is unset |

### 5.2 Path counts, by timing

Seconds for `re.search` on `x` repeated `n` times, then `b`. Timeout 5 s.

| Pattern | n=14 | n=18 | n=22 | Reading |
|---|---|---|---|---|
| `(xa*)*$` | 0.0001 | 0.0001 | 0.0001 | Flat |
| `(x(a*)*)*$` | 0.0037 | 0.0499 | 0.8236 | Exponential |
| `(x(a?)*)*$` | 0.0039 | 0.0520 | 0.8457 | Exponential |
| `(x(a*)*?)*$` | 0.0037 | 0.0516 | 0.8411 | Exponential |
| `(x(\|))*$` | 0.0026 | 0.0446 | 0.6843 | Exponential |
| `(x(a\|)*)*$` | 0.0032 | 0.0523 | 0.8053 | Exponential |
| `(x(a*)+)*$` | 0.0039 | 0.0699 | 1.1937 | Exponential |

The input contains no `a` at all. The inner construct never consumes a character. Yet
wrapping it changes a flat pattern into an exponential one.

**Conclusions.**

- At a position where an inner loop's body matches nothing, CPython has two ways past
  it: skip the loop, or run one empty iteration and then leave. Inside an outer loop
  that is two paths per character.
- This matches the rule stated in [04-theory.md](04-theory.md) section 3.1: a loop may
  not start a new iteration at the position where its previous iteration started. One
  empty iteration is allowed. A second is not.
- An empty alternative, `(x(|))*$`, does the same thing with no loop at all. Two ε-paths
  to the same place are enough.
- A model that forbids empty iterations entirely, as ECMAScript's rule does, would call
  all six of these linear and be wrong about CPython. The automaton must count ε-paths
  with multiplicity, under CPython's rule.

## 6. Blow-up when the match succeeds

| Pattern | Input | n=14 | n=18 | n=22 | Reading |
|---|---|---|---|---|---|
| `(a+)+b\|a*c` | `a` * n + `c` | 0.0009 | 0.0091 | 0.1541 | Exponential |

The input **matches** (through the right-hand alternative). The time is spent failing
through every path of the left-hand alternative first.

**Conclusion.** "The input must fail to match" is sufficient for an attack but not
necessary. Suffix search needs the fallback described in
[04-theory.md](04-theory.md) section 8, and this pattern goes into the textbook corpus.

## 7. Other patterns

| Pattern | Input | n=14 | n=18 | n=22 | Reading |
|---|---|---|---|---|---|
| `(a\|b\|ab)*$` | `ab` * n + `c` | 0.0068 | 0.1108 | 1.6748 | Exponential. The pump is two characters long |
| `(\d+)*\.` | `1` * n + `x` | 0.0021 | 0.0254 | 0.3576 | Exponential |

## 8. What has not been measured yet

To do during the build, as tests.

- The same tables on CPython 3.9 through 3.13.
- Lazy quantifier variants of every exponential case.
- Whether CPython's prefix and character-set search optimisations ever lower the degree
  of a polynomial case below what the model predicts.
- The exact degree of `a*a*a*a*$` and `(.*a){8}$`, using step counts from the reference
  matcher. The matcher exists (M2), but `tests/test_matcher_experiments.py` only bounds
  `a*a*a*a*$` (steeper than degree 2, at most degree 5) and does not run `(.*a){8}$`.
- Speed of the reference matcher in steps per second, to set the step budgets from data.
- Time to build the Unicode class tables on first use.
