<div align="center">

<a href="https://sisyphus-redos.vercel.app"><img src="https://sisyphus-redos.vercel.app/assets/ascent.webp" alt="A marble Sisyphus pushes a boulder up a ridge above the Aegean Sea" width="100%"></a>

<img src="https://sisyphus-redos.vercel.app/assets/crest.svg" alt="" width="64">

# Sisyphus

### ReDoS analysis for Python.<br>Prove a regex is safe, or get the input that makes it hang.

[![CI](https://github.com/Junaid2-7777/sisyphus-redos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Junaid2-7777/sisyphus-redos/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/sisyphus-redos?color=F2C400&label=PyPI)](https://pypi.org/project/sisyphus-redos/)
[![Python](https://img.shields.io/badge/python-3.9%20to%203.14-0378CD)](https://pypi.org/project/sisyphus-redos/)
[![Dependencies](https://img.shields.io/badge/dependencies-0-4A6A1E)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)](LICENSE)

[**Website**](https://sisyphus-redos.vercel.app) ·
[**PyPI**](https://pypi.org/project/sisyphus-redos/) ·
[**Benchmarks (JSON)**](https://sisyphus-redos.vercel.app/benchmarks.json) ·
[**Claims ledger**](docs/CLAIMS.md) ·
[**Theory**](docs/04-theory.md)

*Code Olympics Winter Championship 2026 · Precision lane*

</div>

---

Sisyphus decides whether a Python regular expression can be forced into
**catastrophic backtracking** (ReDoS, CWE-1333): the bug that took
Stack Overflow down in 2016, Cloudflare in 2019, and has been patched again
and again in CPython itself.

It never guesses. A pattern is called `LINEAR` only with a proof, and
`EXPONENTIAL` or `POLYNOMIAL` only with an attack string whose slowdown was
measured. Anything else is `UNPROVEN`, with the reason. [C-21]

```console
$ pip install sisyphus-redos
$ sisyphus check "(a+)+$"
pattern   (a+)+$
mode      search
verdict   EXPONENTIAL
growth    ratio 4.19704
attack    'aa' * n + 'b'

Reference matcher
       n       length         steps
       1            3            88
       2            5           412
       3            7         1,744
       4            9         7,108
       5           11        28,600
       6           13       114,604
```

Every extra `'aa'` multiplies the work by about 4. The attack is a Python
expression in `n`, ready to paste into a test.

## Benchmarks at a glance

| | Result |
|---|---|
| **Real ReDoS incidents** (CVEs and outages, each copied from its fixing commit or post-mortem) | **22 of 22 never called safe.** 16 found vulnerable with a working attack, 6 rejected by feature name. [C-25] |
| **Known-safe patterns**, including shapes that naive checkers flag, such as `(a+b)+` | **62 of 62 proved `LINEAR`**, and each is re-measured at n and 4n to confirm the linear bound. [C-26] |
| **Syntax agreement with CPython** | **600,000** differential comparisons against `re`'s own parser. [C-11] [C-15] |
| **Character classes** | **All 1,114,112 code points** checked for `\d`, `\s` and `\w`, in Unicode and ASCII modes. [C-14] |
| **Mutation testing** | **8 of 8** seeded bugs caught. [C-20] |
| **Test suite** | **1,391 tests**, green on **18 CI cells**: Linux, macOS and Windows × Python 3.9 to 3.14. |
| **Dependencies** | **0**. Standard library only, from the analyser to the tests. |

Every number above is reproducible from this repository; see
[Verify it yourself](#verify-it-yourself). Every corpus result, pattern by
pattern, is published as JSON at
[sisyphus-redos.vercel.app/benchmarks.json](https://sisyphus-redos.vercel.app/benchmarks.json).

### Real incidents it catches

| Incident | Verdict | Attack found |
|---|---|---|
| Stack Overflow outage, 20 July 2016 | `POLYNOMIAL` n² | `'a' + ' ' * n + 'a'` |
| Cloudflare global outage, 2 July 2019 | `POLYNOMIAL` n⁴ | `'"' * n` |
| Pygments, CVE-2021-27291 | `EXPONENTIAL` | `'00' * n` |
| sqlparse, CVE-2021-32839 | `EXPONENTIAL` | `'\r\n\r\n' * n + 'a'` |
| python-multipart, `Content-Type` parser | `EXPONENTIAL` | `'a="' + '\\a\\a' * n` |
| urllib3, CVE-2021-33503 | `POLYNOMIAL` n² | `'a@' * n + '#'` |
| Django `urlize`, CVE-2018-7536 | `POLYNOMIAL` n³ | `'a@a.' * n + ' '` |
| Jinja2 `urlize`, CVE-2020-28493 | `POLYNOMIAL` n² | `'.' * n + 'a'` |
| CPython `tarfile`, CVE-2024-6232 | `POLYNOMIAL` n² | `'0' * n` |
| CPython `difflib`, CVE-2018-1061 | `POLYNOMIAL` n² | `' ' * n + 'a'` |
| CPython `poplib`, CVE-2018-1060 | `POLYNOMIAL` n² | `'+OK' + 'a<' * n` |
| CPython `importlib.metadata`, bpo-46474 | `POLYNOMIAL` n³ | `'a' + ' ' * n + '!'` |

The full corpus, with source links, is in [`corpus/incidents.json`](corpus/incidents.json).

## Why Sisyphus

| | Shape-based regex linters | **Sisyphus** |
|---|---|---|
| How it decides | Pattern shape, such as nested quantifiers | Automaton analysis, then measurement |
| "Safe" means | No suspicious shape seen | **Proved** linear |
| "Vulnerable" means | Suspicious shape seen | **Measured** slowdown with a concrete attack |
| When unsure | Picks one side | Says `UNPROVEN`, with the reason, and exits 3 [C-01] |
| Same answer on any machine | Yes | Yes: step counts, not wall-clock time |
| Unsupported syntax | Often ignored | Rejected by name and position [C-10] |

## Quick start

```sh
pip install sisyphus-redos            # or: pipx install sisyphus-redos
```

```sh
sisyphus check "(a+)+$"               # one pattern: verdict, attack and measurements
sisyphus check "\s+$" --mode fullmatch
sisyphus check "(a|aa)+$" --json      # one JSON object for scripts and CI
sisyphus check "(a+)+$" --confirm     # also time the attack on this machine's re
sisyphus scan src/                    # every constant regex in your .py files
sisyphus                              # interactive prompt
```

No install? From a clone, `python -m sisyphus` works the same, with nothing
beyond Python 3.9.

### Use it in CI

| Exit | Meaning |
|---|---|
| `0` | `LINEAR`, or below the `--fail-on` threshold |
| `1` | Vulnerable: `EXPONENTIAL`, or `POLYNOMIAL` at the default threshold |
| `2` | Rejected pattern or usage error |
| `3` | `UNPROVEN`: never reported as success, at either threshold [C-01] |

`\s+$` in search mode is `POLYNOMIAL`, degree 2; with `--fail-on exponential`
it exits 0. `^\w+@\w+\.com$` is `LINEAR` and exits 0. `--json` adds the
witness as `prefix`, `pumps`, `suffix` and a `python` expression. [C-22]

### Scan a codebase

`sisyphus scan PATH` parses `*.py` files with `ast` and **never runs them**.
It checks every constant pattern passed to an `re` function, lists patterns
built at run time as dynamic, and prints each finding as `path:line:column`
with its verdict. Files it cannot read are skipped with a reason. [C-24] It
follows `import re as r` and `from re import compile` aliases, and ignores a
name the file rebinds rather than guessing. [C-27]

### Confirm on your own machine

`--confirm` times the attack on the host's real `re` module, each run in a
child process with a 5 second timeout. The timings are reported as extra
evidence and never change the verdict. [C-23]

## How it works

```
pattern ─► parse ─► compile ─► automaton ─► ambiguity search ─► attack ─► measure ─► verdict
```

1. **Parse** exactly as CPython does. Anything outside the supported dialect is
   rejected with its feature name and position. [C-10]
2. **Compile** to a backtracking program, and from it an automaton for the chosen
   mode: `search`, `match` or `fullmatch`.
3. **Search for ambiguity.** Product-automaton searches look for two loops that
   read the same text (exponential) or chains of them (polynomial, with a
   predicted degree).
4. **Build the attack.** Each finding becomes a prefix, a pump repeated `n`
   times, and a suffix that forces the match to fail.
5. **Measure** the attack on an independent reference matcher that counts steps,
   under fixed budgets. Growth must pass a strict fit before it is reported.

The reference matcher does not import the analysis, so it is a genuine check on
it. Why each step is sound is set out in [the theory](docs/04-theory.md).

| Verdict | Reported only when |
|---|---|
| `LINEAR` | Proved: every input has a bounded number of matching paths |
| `EXPONENTIAL` | Measured: consistent growth ratio per pump, attack shown |
| `POLYNOMIAL` | Measured: settled log-log slope, degree shown |
| `UNPROVEN` | Neither; the reason is analysis budget, measurement budget or no witness |

## Interactive tools

**Terminal.** Type `sisyphus` (or `python -m sisyphus`) to enter raw patterns.
`:help` lists commands, `:mode match` changes the mode and `:quit` leaves. [C-03]
In a colour terminal it opens under a green-to-yellow SISYPHUS banner, with
session and example panels, and shows each verdict in framed panels with step
bars. `python -m sisyphus tui` uses a temporary screen; it scales to fit,
falls back to plain text with redirected output or `NO_COLOR`, and restores
the screen when you leave. [C-17]

**Find an error.** The caret points to the character, counting from zero; the
diagnostic goes to standard error with exit 2. [C-02]

```console
$ sisyphus check "a|*b"
error: syntax: nothing to repeat
  a|*b
    ^ position 2
```

**Read the compiled pattern.** `explain` prints the syntax tree with source
spans, the exact program and the automaton size per mode. [C-12]

```console
$ sisyphus explain "(ab)"
Syntax tree  [start, end) in characters
[0,4) Capture 1
  [1,3) Sequence
    [1,2) Char 'a'
    [2,3) Char 'b'

Program  5 instructions
0  SAVE 0
1  CHAR 'a'
2  CHAR 'b'
3  SAVE 1
4  MATCH

Automaton  search: 3 states
Automaton  match: 2 states
Automaton  fullmatch: 2 states
```

**Browser playground.** `python -m sisyphus playground` serves a local page:
select a tree row to highlight its source span, or read the program alongside
the tree. It uses the local Python process and bundled assets; stop it with
Ctrl-C. [C-18] Its compatibility examples show the local Python compiler's
answer next to the dialect rejection, and never run a match. [C-19]

**Input.** `check` takes one positional pattern, `--stdin` or
`--pattern-file FILE`; the last two read UTF-8 and remove one final line
ending. `--json` prints one object on standard output, rejections included. [C-04]
A decoding failure reports a byte offset; regex diagnostics use character
offsets. [C-06]

## Verify it yourself

```sh
git clone https://github.com/Junaid2-7777/sisyphus-redos.git
cd sisyphus-redos
python -m unittest                    # the whole suite, nothing to install
python -m tools.evidence --deep       # suite plus the extended syntax comparisons
python -m tools.mutate                # the mutation sample
```

| Check | Independent reference |
|---|---|
| Syntax and report encoding | 600,000 extended comparisons across printable, metacharacter and Unicode inputs; CPython supplies the syntax results, with [documented exceptions](tests/support.py). [C-11] [C-15] |
| Matching and captures | 60 [bounded formats](corpus/formats.json), each with a match and a near miss verified by `re.fullmatch`. [C-13] |
| Character classes | All 1,114,112 code points for each of `\d`, `\s` and `\w` in Unicode and ASCII modes, compared with `re`. [C-14] |
| Program and display | Hand-compiled instruction counts, fixed report records and byte comparisons across hash seeds. [C-11] [C-12] |
| Incidents and safe patterns | Sources and CPython timings for the incidents; written reasons and a linear-bound measurement for every safe pattern. [C-25] [C-26] |
| Mutation | Eight fixed edits in a temporary copy. The [first run](docs/evidence/mutations-initial.json) caught seven; the survivor became a regression test, and the [repeat run](docs/evidence/mutations.json) caught all eight. It samples the terminal, listings, input and report formatting. [C-20] |

The [recorded validation run](docs/evidence/validation.json) (CPython 3.14.7,
seed `20261219`) passed all 1,340 tests then in the suite on each of the
[18 CI configurations](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50608198026).
`tools.evidence` writes progress to standard error and the JSON record to
standard output. [C-15]

**Every claim here is tested.** Each claim marker in this README, such as the `C-25` after the incident results, maps to a
row of the [claims ledger](docs/CLAIMS.md), and a
[ledger test](tests/test_claims_ledger.py) fails if a marker, a row or a named
test goes missing. [C-16]

### Edge cases

| Input | What the tests check |
|---|---|
| Empty | An empty argument, an empty file and empty stdin give the same pattern. [C-05] |
| Malformed | A syntax error keeps its position across input sources. [C-04] |
| Huge | A bounded read stops early; when the full pattern is unavailable, JSON uses `null`. [C-07] |
| Ambiguous | Brackets, braces and numeric escapes are checked against Python's regex compiler. [C-08] |

## Scope

- **Limits:** 10,000 characters, 200 nested groups and 20,000 compiled
  instructions; errors name the limit reached. [C-09] Every analysis loop has a
  fixed budget, so the tool always finishes.
- **Dialect:** backreferences, lookahead, lookbehind, conditionals, possessive
  quantifiers, atomic groups, scoped flags, case-insensitive matching and `\z`
  are rejected by name rather than approximated. [C-10] See the
  [dialect](docs/03-regex-dialect.md).
- The CLI takes text patterns.

## Design principles

- **Three verdicts, never two.** An inconclusive answer is never folded into "safe".
- **Deterministic.** Budgets count steps, not seconds, so a fast and a slow
  machine give the same answer.
- **Positions are exact.** Diagnostics point into the original text, even when a
  character is escaped for display. [C-06] [C-12]
- **Independently checkable.** Parser and compiler are tested separately, and the
  report renderer takes a fixed result, so formatting is checked on its own. [C-11]
- **Bounded input.** Size is checked before compilation, and instruction count
  separately: a short pattern and a small program are different limits. [C-07] [C-09]

## Documentation

[Product spec](docs/02-product-spec.md) ·
[Regex dialect](docs/03-regex-dialect.md) ·
[Theory](docs/04-theory.md) ·
[Architecture](docs/05-architecture.md) ·
[Test plan](docs/06-test-plan.md) ·
[Claims ledger](docs/CLAIMS.md)

## AI use

Junaid Ahamed chose the project and made the scope and interface decisions.
Claude Code helped research the contest, plan the design and write most of the
core code, tests and documentation. Codex wrote the CLI validation, prompt,
report formatting, syntax listing, format examples, evidence tool, terminal
and browser interfaces and mutation sample. The
[AI usage log](docs/11-ai-usage-log.md) records each session and how its
work was checked.

## License

[MIT](LICENSE)
