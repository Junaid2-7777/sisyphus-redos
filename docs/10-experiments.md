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
- The exact degree of `a*a*a*a*$` and `(.*a){8}$`: done, as the measurement rules see it
  on the reference matcher, in section 9.
- Speed of the reference matcher in steps per second, to set the step budgets from data.
- Time to build the Unicode class tables on first use.

## 9. Degrees of `a*a*a*a*$` and `(.*a){8}$` on the reference matcher

19 December 2026. Step counts from `sisyphus.matcher.run` on the exact program in
`search` mode, not timings, for the two textbook rows whose expected verdict the test
plan leaves open. Attack strings built by hand: no prefix, pump `a`, suffix `b`, which
is what the witness search of architecture section 5.4 should produce (the label `.`
samples to `a`; `b` stands for the atom of every other character). Pump counts follow
architecture section 5.5 (`1, 2, 3, 5, 8, 12, 17, ...`), each run within 500,000 steps,
and the polynomial rule of [04-theory.md](04-theory.md) section 9 applied by hand.
Slopes are `log(s_b / s_a) / log(L_b / L_a)` over the string length `L = n + 1`.

| Pattern | n | 1 | 2 | 3 | 5 | 8 | 12 | 17 | next |
|---|---|---|---|---|---|---|---|---|---|
| `a*a*a*a*$` | steps | 96 | 247 | 558 | 2,090 | 9,273 | 40,422 | 160,872 | n = 25 over 500,000 |
| | slope | | 2.33 | 2.83 | 3.26 | 3.67 | 4.00 | 4.24 | |
| `(.*a){8}$` | steps | 57 | 131 | 285 | 1,233 | 10,164 | 148,326 | | n = 17 over 500,000 |
| | slope | | 2.05 | 2.70 | 3.61 | 5.20 | 7.29 | | |

- `a*a*a*a*$`: four points of at least 1000 steps, last slopes 4.00 and 4.24, within
  0.3 of each other, the last above 1.6. **POLYNOMIAL, degree 4** (4.24 rounded). Theory
  predicts 5 (retry plus four loops), so the verdict carries a note. Prefixes of one to
  three `a` give last slopes 4.28, 4.32 and 4.35: degree 4 again. Total steps for the
  series, the stopped run included: 713,558.
- `(.*a){8}$`: three points of at least 1000 steps, last slopes 5.20 and 7.29, which
  differ by more than 0.3. The per-run limit stops the series while the slope is still
  rising, so no degree can be fitted. The same holds for every prefix of zero to eight
  `a` and every pump of two to eight `a`. By architecture section 5.5 the series was
  stopped by the per-run limit with a last slope above 1.6: **UNPROVEN, reason
  `measurement budget`**. Total for one series: 660,196 steps.
- With the doubling series of the first plan (`n = 1, 2, 4, 8, ...` and slopes over
  `n`), `a*a*a*a*$` also failed to fit (last slopes 3.04 and 3.76), which is why
  theory section 9 moved to the `sqrt(2)` series.
- The ten exponential textbook rows were checked the same way with hand-built attack
  strings (pump `a`, `aa`, `x`, `xx`, `ab`, `0` or `00`; a suffix outside the pattern's
  characters): each passes the exponential rule within the first six to seven pumps.

## 10. Patterns from the M4 adversarial review

19 December 2026. A review by independent agents tried to break `verdict.decide`. Step
counts are from `sisyphus.matcher.run`; CPython timings are the reviewers', on CPython
3.14.7, each a single run, so only their growth matters.

| Pattern, mode | What was wrong | Evidence | Fix |
|---|---|---|---|
| `^(?:\d\|\w)+$`, search | `EXPONENTIAL`, ratio 4.07 | CPython merges an alternation of single characters into one set (`re.DEBUG`: `IN CATEGORY_DIGIT CATEGORY_WORD`); `re.search` on `'00' * n + ' '` is linear, 0.0017 s at `n = 100000` | The parser reproduces CPython's two alternation rewrites (dialect doc) |
| `[ab]*[ab]*[ab]*$\n(?:b\|b)*c`, search | `EXPONENTIAL`, ratio 2.36 | Matcher steps on `'\n' + 'bb' * n`: 29,695, 62,922, 261,157, 743,917, 3,383,012 at `n = 8, 10, 15, 20, 30`, about `n^4`. Ratios at `n = 1..17`: 3.69, 2.67, 2.19, 1.92, 1.75, 1.63, 1.55, ..., 1.25, falling. CPython `re.search`: 0.016, 0.229, 3.46 s at `n = 40, 80, 160` | Settling rule for ratios (theory section 9) |
| `b*b*b*b*$\n(?:b\|b)*c`, search | `EXPONENTIAL`, ratio 2.77 | Ratios 4.59, 3.20, 2.55, 2.20, 1.97, 1.81, 1.70, 1.62, falling; CPython 0.24, 6.5, 193 s at `n = 40, 80, 160` (degree 5) | Same |
| `(?:a\|b){76,}a*c`, match | `POLYNOMIAL` 3 | Matcher steps on `'a' * L`: 303,108, 1,478,540, 6,488,019, 27,141,437 at `L = 421, 842, 1684, 3368`, ratios falling to 4.18; CPython 0.013, 0.052, 0.230 s at `L = 5000, 10000, 20000` | Degree capped at `d + 1` |
| `a+a{0,1000}b`, match | `POLYNOMIAL` 2 | Matcher steps on `'a' * L`: 2,506,504, 7,513,504, 17,527,504, 37,555,504 at `L = 1000, 2000, 4000, 8000`, linear past 1000; CPython 0.002, 0.004, 0.008, 0.016 s at `L = 2000..16000` | Widened-loop rule |
| `(a\|a)*a*a*a*a*a*$\|(bb\|bb)*$`, search | `UNPROVEN`, `measurement budget` after one of 11 candidates, 4.22M of 5M steps unspent | The first candidate is stopped by the per-run limit; later `(bb\|bb)*` candidates measure ratios 3.82 and 3.89 with the same shared budget; CPython `re.search` on `'bbbb' * n + 'a'`: 0.001, 0.004, 0.014 s at `n = 6, 7, 8` | Measuring goes on until the total runs out |
| `(a\|a\|a)+$`, `(\d+\|\w+)+$`, `(a\|a\|a\|a)+$`, search | `UNPROVEN`, `measurement budget` | Ratios per pump 9.88, 9.15, 9.02; 9.47, 9.09, 9.02; 16.65, 16.07: the per-run limit stops the series after three or four points. CPython `re.search(r'(\d+\|\w+)+$', '0' * n + ' ')`: 0.009, 0.086, 0.931, 8.698 s at `n = 10, 12, 14, 16` | Open question T14, decided (b): the first two are now `EXPONENTIAL` on four points (ratios after the parser rewrite 10.2, 9.2, 9.1 and 9.47, 9.09, 9.02); `(a\|a\|a\|a)+$` stays `UNPROVEN` (17.1, 16.1). CPython `re.search(r'(a\|a\|a)+$', 'a' * n + 'b')`: 0.0008, 0.0055, 0.0401 s at `n = 8, 10, 12` |

Exponential series of the ten textbook rows, last ratios before the per-run stop, for
the settling rule: `(a+)+$` 4.08, 4.02, 4.01, 4.00; `(a|aa)+$` 4.36, 4.27, 4.25;
`(a|b|ab)*$` 2.33, 2.18, 2.10, 2.06; `(a+)+b|a*c` 3.89, 3.89, 3.95. All settle within 5%
at a ratio of 2 or more.

## 11. Sourced incident corpus (20 December 2026)

`corpus/incidents.json` holds 22 patterns, each copied from the fixing commit's patch
or the vendor's post-mortem named in its `source` field: 12 from CPython's standard
library, 8 from Python packages with advisories, and the Stack Overflow (2016, .NET)
and Cloudflare (2019, WAF) outages. Four of the patches were re-fetched independently and
show the same removed line. Bytes patterns are checked as str patterns with `re.ASCII`.

Outcomes of `decide` in the mode each incident used (none is `LINEAR`):

| Outcome | Count | Entries |
|---|---|---|
| `EXPONENTIAL` | 3 | pygments float rule, sqlparse StripComments, python-multipart |
| `POLYNOMIAL` | 13 | urllib3 authority and Stack Overflow trim (both after the T15 fixes), difflib, poplib, cookiejar ISO date, tarfile, importlib.metadata (3), configparser, ftplib, Cloudflare (4), jinja urlize, black (3), Django urlize (3); degree 2 unless shown |
| `REJECTED` | 6 | `IGNORECASE` flag: both urllib.request realm regexes, sqlparse strings, setuptools; lookahead: cookiejar loose date, nltk |

So 16 of 22 are found vulnerable (73%) and the other 6 are outside the dialect and are
rejected by name. Before the two T15 fixes, the Stack Overflow and urllib3 patterns
ended `UNPROVEN`, no witness.

## 12. Verdict fuzzing (20 December 2026)

`tests/test_fuzz.py` checks properties F6 to F10 on generated patterns, seed 20261220.
The default run takes 30 patterns: 18 `LINEAR`, 10 `UNPROVEN`, 2 `EXPONENTIAL`. A deep
run with `SISYPHUS_FUZZ=300` passed all 300 in 77 s on the development laptop.

