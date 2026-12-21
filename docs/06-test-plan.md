# Test plan

In the Precision lane the test suite is half the submission. Judges run it, read it, and
then attack the program themselves. This plan is written so that each of those three
activities goes well.

## 1. Principles

1. **Expected values come from outside the code under test.** Syntax and match results
   are checked against CPython's `re`. Costs are checked against step counts from the
   reference matcher, which shares no logic with the analysis. Verdicts on known
   patterns are checked against published results.
2. **Every README claim has a test, and a test proves that it does.** Section 8.
3. **Every limit has a test at the boundary.** One below passes, at the limit behaves as
   specified, one above is rejected cleanly.
4. **Every rejection has a test.** For each unsupported construct and each syntax error
   in [03-regex-dialect.md](03-regex-dialect.md): the kind, the message and the position.
5. **Tests are deterministic.** Fixed seeds. No assertions on wall-clock time in the
   default suite.
6. **Tests read as specifications.** One behaviour per test, named for the behaviour:
   `test_dollar_matches_before_final_newline`, not `test_anchor_3`.
7. **No test is written by copying the program's output.** When an expected value is not
   obvious, the test says where it came from in a comment: the oracle, a hand
   calculation, or a cited source.

## 2. The one command

```
python -m unittest
```

Run from the repository root on a fresh clone, with nothing installed. Target: under 90
seconds, ending with `OK` and the test count.

Optional runs:

| Command | What it adds | Time |
|---|---|---|
| `python -m unittest -v` | Per-test names, to read alongside the claims ledger | Same |
| `SISYPHUS_FUZZ=200000 python -m unittest` | Sets the iteration count of every fuzz family to this value, in place of each module's default. `SISYPHUS_FUZZ_SEED` changes the seed (default 20261219) | Minutes |
| `python -m tools.evidence --deep` | Repeats the suite and runs the validation comparisons from section 11 | Minutes |

On Windows set environment variables with `set` or PowerShell's `$env:` syntax first.
Host confirmation is `tests/test_confirm.py`.

## 3. Test modules

```
tests/
  __init__.py
  support.py                    # re oracle, version table, generators, seed patterns; corpus loader to come
  test_charset.py
  test_syntax.py                # tree equality, hashing and repr at the nesting limit
  test_errors.py                # error types, JSON error object, caret rendering, limit values and names
  test_parser_accepts.py
  test_parser_rejects.py
  test_parser_vs_re.py          # differential, syntax; fuzz F1 to F3
  test_program.py
  test_program_analysis.py      # analysis program: written-out and widened counted repeats
  test_matcher_semantics.py
  test_matcher_vs_re.py         # differential, match results; fuzz F4
  test_matcher_experiments.py   # every measured case in 10-experiments.md, in step counts
  test_automaton.py
  test_automaton_vs_matcher.py  # path counts agree; fuzz F5
  test_budget.py                # work budgets and counted character set operations
  test_ambiguity.py
  test_alphabet.py              # atoms of T
  test_paths.py                 # most paths on one string (the LINEAR rule, T7)
  test_witness.py               # prefix, pump, suffix candidates
  test_measure.py               # step budget, series, exponential and polynomial fits
  test_verdict.py               # the decision procedure on small cases
  test_verdict_textbook.py      # corpus/textbook.json
  test_verdict_incidents.py     # corpus/incidents.json: never LINEAR
  test_verdict_safe.py          # corpus/safe.json: all LINEAR
  test_formats.py               # fullmatch examples and capture spans against CPython
  test_linear_bound.py          # section 4.8 on every LINEAR corpus entry
  test_limits.py
  test_hostile_input.py
  test_pattern_input.py       # UTF-8, line endings, bounded reads and EOF
  test_cli.py
  test_tui.py                 # banner sizing, colour, restoration and prompt behaviour
  test_playground.py          # loopback HTTP, source offsets and compiler comparisons
  test_mutate.py              # mutation isolation and scoring rules
  test_check.py               # check options, streams, diagnostics and pipe closure
  test_explain.py             # syntax tree spans and exact instruction listing
  test_report.py              # text formatting and exit statuses for fixed results
  test_json_schema.py
  test_scan.py
  test_determinism.py
  test_fuzz.py                # F6 to F10 on verdicts; F1 to F5 live with their tests
  test_claims_ledger.py
  test_evidence.py            # successful counts and reproducible syntax checks
  test_confirm.py             # host confirmation rule and a live CPython run
```

## 4. What each layer tests

### 4.1 Character sets

- Normal form: overlapping, adjacent, unsorted and duplicate inputs all normalise to the
  same tuple.
- Algebra, checked against Python `set` on a small universe: union, intersection,
  negation, double negation, De Morgan.
- Edges: empty set, full set, code point 0, code point `0x10FFFF`, surrogates.
- `sample()` is deterministic and always a member.
- **Oracle test:** for every code point, membership in `digit_class`, `space_class` and
  `word_class`, with `ascii_only` false and true, equals what `re` matches for `\d`,
  `\s`, `\w` without and with `re.ASCII`.

### 4.2 Parser

- One accepting test per row of [03-regex-dialect.md](03-regex-dialect.md) sections 2
  and 3, asserting the tree shape.
- One rejecting test per row of sections 4 and 5, asserting kind, message and position.
- Positions: caret lands on the right character for errors at offset 0, in the middle,
  at the last character, and one past the end.
- Flag `x`: whitespace, comments, escaped whitespace, whitespace inside classes,
  `#` inside classes.
- The `{` literal rule: every shape listed in 2.4.
- **Differential test against `re.compile`** over the corpus and generated patterns: the
  three rules in [03-regex-dialect.md](03-regex-dialect.md) section 1, with the version
  table from section 6.

### 4.3 Reference matcher

- One test per row of [03-regex-dialect.md](03-regex-dialect.md) section 7.
- Greedy versus lazy for every quantifier form.
- Counted loops at 0, 1, min, max, min = max, and unbounded.
- The empty-iteration rule: each measured case from [10-experiments.md](10-experiments.md).
- Backtracking restores loop state and captures (patterns designed to fail deep and
  succeed on a later alternative).
- Step budget: a run needing exactly `budget` steps completes; the run that would
  dispatch step `budget + 1` raises `BudgetExceeded` with `steps == budget`.
- **Differential test against `re`:** for each pattern and each of `search`, `match`,
  `fullmatch`, on inputs drawn from the pattern's own alphabet plus boundary characters:
  same match or no match, same span. Group spans compared as well where both sides
  define them.

### 4.4 Automaton

- Hand-checked small cases: state count, transitions and labels for `a`, `ab`, `a|b`,
  `a*`, `(a+)+`, `(a|a)*`, `(a*)*`, `a{2,3}`.
- Copy numbers: `(a+)+` yields two copies of the `a` state. `a+` yields one.
- Empty-iteration pruning: the ε-walk terminates on `(()*)*`, `((a*)*)*`, `(a?)*`,
  `(|a)*`, and nested combinations.
- **Agreement with the matcher:** for random small patterns and strings, the number of
  paths of `T` on the string equals the number of distinct partial paths the matcher
  visits, counted by an instrumented run (`count_consumptions` on both sides,
  [05-architecture.md](05-architecture.md) section 4.4). This is the test that the
  automaton means what the theory says it means. Where `T` over-approximates (`$`
  without flag `m`, a widened counted repeat) the test asserts "at least" instead of
  "equal".

### 4.5 Ambiguity

- Hand-built automata with known class: unambiguous, finitely ambiguous, polynomial of
  degree 1, 2 and 3, exponential.
- Cross-check: for small random automata, an independent oracle decides the class and
  degree from path counts capped at 2, closed over all words (so it covers every word
  length, not only short ones), and must agree with the reported class, degree and IDA
  pairs. Every finding is also pumped and its paths counted by brute force: an EDA
  cycle read `k` times gives at least `2^k` paths, an IDA word read `k` times at least
  `k`.
- Budget behaviour: a constructed automaton that exceeds the product budget returns the
  budget outcome and not "no IDA".

### 4.6 Witness and measurement

- Step accounting. Check charges below, at and above each limit. Refused requests
  leave the balance unchanged, even when interleaved with valid charges in any order.
  An exhausted budget grants zero steps. Separate budgets have independent balances.
- For every positive verdict in the corpus: prefix + pump + suffix is a real string, and
  re-measuring it in the test at lengths different from those the tool used shows the
  same class.
- The suffix guarantees failure when the tool says it does: the reference matcher
  returns no match on the attack string.
- Measurement classification on synthetic step series: exact doubling, ratio 1.6,
  quadratic, cubic, linear, noisy small values, too few points.
- Thresholds from [04-theory.md](04-theory.md) section 9 each have a just-inside and a
  just-outside case.

### 4.7 Verdicts

Three corpus files, each entry with pattern, mode, flags, expected outcome, and for
positive cases the expected class and degree. Section 6 describes them.

- `textbook.json`: classic patterns. Exact expected verdicts.
- `incidents.json`: patterns from real outages and advisories. Expected to be found
  vulnerable in the mode the incident used.
- `safe.json`: patterns that must be `LINEAR`, including ones that naive checkers flag.

### 4.8 The linear bound

For every `LINEAR` verdict in the corpus and in the fuzzer's output:

- For each loop in the pattern, build strings that pump a character the loop accepts,
  with several suffixes, at lengths `n` and `4n`.
- Assert `steps(4n) <= 4.6 * steps(n) + c`.

This cannot prove linearity. It is the empirical check that the proof was applied to
the right automaton.

### 4.9 Command line

Each run in a child process, asserting standard output, standard error and exit code.

- Every row of the exit code table in [02-product-spec.md](02-product-spec.md) section 6.
- `--stdin`, `--pattern-file`, positional pattern: same result for the same pattern.
- No arguments opens the prompt. Scripted input covers `:help`, `:mode`, `:quit`,
  raw lines, malformed lines and EOF. Inject Ctrl-C at the read to avoid sending
  a signal to the test runner's process group.
- Usage errors: missing pattern source for `check`, unknown command, unknown option, missing value, bad
  `--mode`, bad `--flags`, bad `--max-steps` (zero, negative, non-numeric).
- Output hygiene: no colour codes when not a terminal, no traceback on any tested path,
  closed output pipe handled.
- `--version`, `--help` for every command.

### 4.10 JSON

- Key set and key order for every outcome.
- Types of every field.
- Parses back with `json.loads`.
- Byte-identical across two runs.
- Characters needing escapes in pattern and witness (quotes, backslashes, control
  characters, non-ASCII, lone surrogates) survive a round trip.

For synthetic Python strings the oracle checks the original code points, the
exact JSON escapes and the decoded UTF-16 units. An adjacent high and low
surrogate encode a single character under [RFC 8259 section 7](https://www.rfc-editor.org/rfc/rfc8259.html#section-7).
The test for the pair in seed 20261219 checks both escapes and the original
error position. Lone surrogates still round-trip unchanged with
[Python's JSON decoder](https://docs.python.org/3/library/json.html#character-encodings).
These inputs are constructed in memory. The stream reader requires strict UTF-8.

### 4.11 Scanner

Fixture directory with files covering: each supported function, constant flags, string
concatenation, raw strings, f-strings (dynamic), variables (dynamic), nested calls,
a file with a syntax error, a file with a bad encoding declaration, an empty file, a
file with only comments, a bytes pattern, a non-`.py` file, a skipped directory, and a
symbolic link loop where the platform allows creating one.

Asserts line and column for every finding, the dynamic count, the skipped-file report,
ordering, and exit codes with and without `--strict`.

### 4.12 Determinism

- Same input twice in one process and across two processes: identical text and JSON.
- With `PYTHONHASHSEED` set to three different values: identical output.

## 5. Hostile input

`check` runs the full decision procedure, so an accepted pattern gets a verdict;
the empty pattern is `LINEAR`. See the [current commands](../README.md).

The brief names four kinds of judge input. Each has its own group in
`test_hostile_input.py`, and the README lists them under the same four headings.

### 5.1 Empty

| Input | Expected |
|---|---|
| Empty pattern | `LINEAR`, exit 0 |
| Pattern of one space | `LINEAR` |
| `()`, `(?:)`, `(\|)`, `()*`, `(()\|())*` | Valid. Verdict produced, no hang |
| `[]` | Syntax error: unterminated character set |
| `[^]` | Syntax error |
| Empty standard input with `--stdin` | Treated as the empty pattern |
| Empty pattern file | Same |
| `scan` on an empty directory | "0 files", exit 0 |
| `scan` with a path that does not exist | Error naming the path, exit 2 |

### 5.2 Malformed

Every syntax error in [03-regex-dialect.md](03-regex-dialect.md) section 5.1, plus:

| Input | Expected |
|---|---|
| Random printable strings, 10,000 of them | Each is accepted or rejected with a `SisyphusError`. Never another exception |
| Random strings over the regex metacharacters only | Same |
| Random Unicode including surrogates and NUL | Same |
| Invalid UTF-8 on standard input and in a pattern file | Clean error with byte offset, exit 2 |
| A pattern file that is a directory, or unreadable | Clean error, exit 2 |
| Truncations of every corpus pattern at every length | Accepted or rejected cleanly, and agreeing with `re.compile` |

### 5.3 Huge

| Input | Expected |
|---|---|
| Pattern of 10,000 characters (at the limit) | Analysed |
| Pattern of 10,001 characters | `too large`, immediately |
| Pattern of 5 MB | `too large`, without reading it into the parser |
| 10,000 nested group pairs | `too large: pattern length`. The 20,000 characters hit the length check first, per dialect section 5 |
| 5,000 nested group pairs | `too large: nesting depth` at position 200. No `RecursionError` |
| 5,000 alternatives `a\|a\|a...` | Verdict or `too large`. No hang |
| `a{1000000}`, `(a{1000}){1000}`, `((a{50}){50}){50}` | `too large` or widened analysis. Bounded time |
| `(a?){200}a{200}`, `(a\|b\|c\|d)*` repeated in sequence 100 times | Bounded by the analysis budgets. `(a?){200}a{200}` stops at the counted repeat copies limit, because `a?` can match the empty string and so cannot be widened: `UNPROVEN: analysis budget` |
| `[\u0000-\U0010FFFF]`, classes with thousands of ranges | Handled by interval arithmetic |
| `scan` on a 6 MB file | Reported and skipped |
| `--max-steps` at 1, and at a very large value | Honoured. At 1, positive verdicts become `UNPROVEN: measurement budget` |

A watchdog in these tests fails any case that runs longer than a generous fixed time, so
a hang shows up as a failure and not as a stuck test run.

### 5.4 Ambiguous

Inputs where a reasonable person could expect either of two behaviours. Each is pinned
to what `re` does, and the README states the choice.

| Input | The question | Pinned answer |
|---|---|---|
| `a{`, `a{}`, `a{,}`, `a{1,`, `{1}` | Quantifier or literal? | Whatever `re.compile` does, by differential test |
| `[a-]`, `[-a]`, `[a\-z]`, `[--a]` | Range or literal hyphen? | Same |
| `[]]`, `[^]]`, `[]` | Is the first `]` literal? | Same |
| `\08`, `\012`, `\1`, `\10` with fewer than 10 groups | Octal or backreference? | Same, and backreferences are rejected as unsupported |
| `(?i)` at the start versus later | Flag or error? | Section 6 of the dialect file |
| `a\|` , `\|a`, `\|` | Empty alternative? | Valid, matches empty |
| `$` and a trailing newline | Where does it match? | Before a final newline, and at the end |
| `^*`, `$*`, `\b+` | Can an assertion be repeated? | Same as `re.compile` |
| `(a*)*` | How many empty rounds? | One, then stop |
| A pattern that is ambiguous but cannot be made slow | Vulnerable or not? | Not reported as vulnerable. `UNPROVEN` or `LINEAR` per section 8 of the theory |
| The same pattern in `search` and `fullmatch` | One verdict or two? | Separate verdicts per mode |

## 6. The corpus

### 6.1 Rules for corpus entries

- Every entry in `incidents.json` carries a `source` field with a URL to a primary
  account (the vendor's post-mortem or the advisory), and the date it was checked.
- A pattern is copied exactly from the source, never reconstructed from memory.
- If a published pattern uses an unsupported construct, it stays in the corpus with the
  expected outcome `REJECTED: unsupported`. Hiding it would overstate coverage.
- No entry is attributed to an incident unless the source shows the pattern.

### 6.2 Incident candidates to source during the build

These are leads. None is to be shipped until the pattern text has been copied from a
primary source and the URL recorded.

| Lead | What to find | Expected class |
|---|---|---|
| Stack Overflow outage, July 2016 | The whitespace-trimming regex from the post-mortem | Quadratic in `search` mode |
| Cloudflare outage, 2 July 2019 | The WAF rule regex from the incident write-up | Super-linear |
| OWASP "Regular expression Denial of Service" page | Its example patterns | Mostly exponential |
| Python standard library advisories | Patterns from fixed ReDoS issues in CPython itself | Mixed. Some use backreferences |
| Widely used packages with published ReDoS advisories | Patterns shown in the advisory or fixing commit | Mixed |

Target: at least 15 sourced incident entries. Fewer, properly sourced, beats more,
unsourced.

### 6.3 Textbook entries

Expected verdicts below are from theory and the measurements in
[10-experiments.md](10-experiments.md). Mode is `search` unless stated.

| Pattern | Expected | Note |
|---|---|---|
| `(a+)+$` | EXPONENTIAL | Measured on CPython |
| `(a\|a)*$` | EXPONENTIAL | Measured |
| `(a\|aa)+$` | EXPONENTIAL | Measured, ratio near 1.6 per character |
| `(a*)*$` | EXPONENTIAL | Measured |
| `(x(a*)*)*$` | EXPONENTIAL | Measured. The empty-iteration case |
| `^(\w+\s?)*$` | EXPONENTIAL | Measured |
| `(?:x+x+)+y` | EXPONENTIAL | Measured |
| `(a\|b\|ab)*$` | EXPONENTIAL | Measured |
| `(\d+)*\.` | EXPONENTIAL | Measured |
| `(a+)+b\|a*c` | EXPONENTIAL | Measured. Blows up although the input matches |
| `\s+$` | POLYNOMIAL, degree 2 | Measured |
| `.*.*=.*` | POLYNOMIAL, degree 3 | Measured |
| `a*a*a*a*$` | POLYNOMIAL, degree 4 or 5 | Measured as steeply polynomial. Exact degree to be established |
| `(.*a){8}$` | POLYNOMIAL, high degree | Measured as steeply polynomial |
| `\s+$` in `fullmatch` mode | LINEAR | From theory |
| `(a+)+` | Not vulnerable | Measured flat. `LINEAR` only if the refinement in theory section 8 lands, else `UNPROVEN` |
| `(xa*)*$` | LINEAR in `match` mode | Measured flat |

### 6.4 Safe entries

Patterns that must come out `LINEAR` in the stated mode. Includes ones that look
dangerous: nested quantifiers over disjoint characters such as `(a+b)+`, alternations
with disjoint first characters, anchored validators with bounded repeats, and typical
identifiers, numbers, dates and UUIDs under `fullmatch`. Target: at least 60.

**Matching evidence.** [formats.json](../corpus/formats.json) contains
bounded spelling rules with one example and one near miss each. The tests
check those labels with `re.fullmatch`, then compare the reference matcher's
overall and capture spans with CPython's. These are examples of syntax and
matching semantics. They carry no performance verdicts and do not count
towards the incident or `LINEAR` targets.

## 7. Fuzzing

`tests/support.py` holds a seeded generator of random syntax trees, with weights tuned
to produce nested loops and overlapping alternatives often. Trees are printed back to
pattern text, which also tests that printing and parsing are inverse.

| Property | Statement |
|---|---|
| F1 | Parsing any string either returns a tree or raises a `PatternError` whose position is either absent or between 0 and the pattern's length (one past the end allowed) |
| F2 | The three differential syntax rules hold against `re.compile` |
| F3 | Printing a tree and parsing it again gives an equal tree |
| F4 | The reference matcher agrees with `re` on match and span, in all three modes |
| F5 | The path count of `T` agrees with the matcher's partial-path count, and is never below it |
| F6 | `LINEAR` verdicts satisfy the bound check of 4.8 |
| F7 | Positive verdicts re-measure to the same class at other lengths |
| F8 | Analysis always terminates within its budgets, with one of the defined outcomes |
| F9 | No input reaches the internal-error path |
| F10 | Output is identical across runs |

Default iterations are sized for the 90-second budget. The count is printed at the end
of the run and quoted in the README from a recorded deep run, with the seed, so the
number can be reproduced.

Every failure the fuzzer finds during the build becomes a named regression test with the
pattern that triggered it.

## 8. The claims ledger

`docs/CLAIMS.md` (created during the build) is a table:

```
| ID   | Claim                                                   | Tests                                             |
|------|---------------------------------------------------------|---------------------------------------------------|
| C-07 | A backreference is rejected as unsupported, with its position | tests.test_parser_rejects.UnsupportedFeatureTests.test_numbered_backreference |
```

`test_claims_ledger.py` enforces:

1. Every test named in the ledger exists and is collected.
2. Every claim marker in the README (written as `[C-07]`) appears in the ledger.
3. Every ledger row is referenced from the README or marked internal.
4. Every unsupported construct in the dialect file has a ledger row.
5. Every limit in `limits.py` has a ledger row.

A claim added to the README without a test turns the suite red. This is the mechanical
answer to "a claim with no test behind it counts against you".

## 9. Mutation run (tier 2)

Run `python -m tools.mutate` from the project root. The tool checks an unmodified
temporary copy, then makes eight fixed changes one at a time in that copy. The
sample covers the TUI, instruction display, input line endings and reporting.
It makes no claim about mutation coverage of the analysis.

Each change runs the test modules with the nearest module first and stops at
the first failure. A survivor must pass the complete baseline count. A named
assertion failure counts as a detection. A stale edit, an import failure,
a skipped test or a crash stops publication of the score. Progress goes to
stderr and the JSON result to stdout. Each edit is restored before the next.

- Run on a sample sized to the time available. The report is committed under
  `docs/evidence/`.
- Survivors are either killed with a new test or listed with a reason.
- The README states the sample size and the kill rate as measured, whatever it is.

## 10. Continuous integration

GitHub Actions, on every push.

| Axis | Values |
|---|---|
| Operating system | `ubuntu-latest`, `macos-latest`, `windows-latest`. Linux runs 3.9 on `ubuntu-24.04`, because `setup-python` has no 3.9 build for Ubuntu 26.04 |
| Python | 3.9, 3.10, 3.11, 3.12, 3.13, 3.14 |

Steps: check out, set up Python, `python -m unittest`. No dependency installation step
exists. Host confirmation runs inside the suite (`tests/test_confirm.py`); there is no separate timing job.

The README carries the CI badge.

## 11. Evidence in the README

Run `python -m tools.evidence --deep` for the suite plus an extended run of
the three syntax and serialization streams in `tests.test_hostile_input`.
Each stream starts at the base seed plus 500, 501 or 502. The extended
totals include the streams' default prefixes. Do not add the default
iteration counts a second time. The command reports the interpreter,
test count, seed, format count, code points per class and completed
comparisons as JSON. A failing or skipped test prevents publication.
The command leaves test progress on standard error.

There are no CLI performance outcome counts, incident totals or mutation
scores in this evidence. Publish those only from actual runs.

## 12. Definition of done for the suite

- [x] `python -m unittest` is green on all 18 [preview CI cells](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50600079270)
- [ ] Every row of the dialect tables has a test
- [x] Every limit has a boundary test (each `L-` row of docs/CLAIMS.md names one)
- [ ] Every hostile-input row in section 5 has a test (the rows that need a verdict are in `tests/test_hostile_verdicts.py`, which found and fixed two gaps on 21 Dec: `scan` now reports the file count, and `--max-steps 1` ends `measurement budget`; the validation rows were not re-audited)
- [x] Corpus: at least 15 sourced incidents (22, `corpus/incidents.json`), the textbook table, at least 60 safe patterns (62, `corpus/safe.json`)
- [x] Fuzz properties F1 to F10 run by default (F6 to F10 in `tests/test_fuzz.py`, 30 patterns by default, `SISYPHUS_FUZZ` for more)
- [x] Claims ledger test is green and README behaviour claims have markers
- [ ] Default run is under 90 seconds on a laptop (not met: 100 to 250 s on the development laptop on 20 Dec)
