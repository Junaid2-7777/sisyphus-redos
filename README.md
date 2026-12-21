# Sisyphus

**Precision · Code Olympics Winter Championship 2026**

[![Tests](https://github.com/Junaid2-7777/sisyphus-redos/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Junaid2-7777/sisyphus-redos/actions/workflows/ci.yml)
[Earlier validation demo (MP4)](https://github.com/Junaid2-7777/sisyphus-redos/releases/download/validation-preview/sisyphus-demo.mp4) · [Test evidence](docs/evidence/validation.json) · [Claims ledger](docs/CLAIMS.md)

Sisyphus decides whether a Python regular expression can be forced into
catastrophic backtracking (ReDoS). `check` answers `LINEAR` only with a
proof, `EXPONENTIAL` or `POLYNOMIAL` only with a measured input that shows
the growth, and `UNPROVEN` with a reason otherwise. [C-21] It also locates
syntax errors and `explain` shows the tree and instructions behind a valid
pattern. [C-02] [C-12]

`UNPROVEN` exits 3 at either `--fail-on` threshold, so an inconclusive
answer is never reported as success. [C-01]

## Install from PyPI

```sh
pip install sisyphus-redos        # or: pipx install sisyphus-redos
sisyphus check "(a+)+$"
```

The package has no dependencies and installs a `sisyphus` command; `python -m sisyphus`
works too. Typed alone in a colour terminal, `sisyphus` opens the interactive prompt
under a shadowed green-to-yellow SISYPHUS banner with session and example panels, and
shows each verdict in framed panels with step bars and a running tally;
piped output, `--json`, `--no-color` and `NO_COLOR` keep the plain format. Version 0.1.0
was published on 21 December 2026 from the `v0.1.0` tag, 0.1.1 added the colour layout and 0.1.2 the panels:
https://pypi.org/project/sisyphus-redos/. The project page, with every corpus result as
JSON at `/benchmarks.json`, is https://sisyphus-redos.vercel.app.

## Run from a fresh clone

Use Python 3.9 or later. The program and tests use the standard library.
On systems where Python is called `python3` or `py -3`, use that launcher.

```sh
git clone https://github.com/Junaid2-7777/sisyphus-redos.git
cd sisyphus-redos
python -m sisyphus explain "(ab)"
python -m unittest
```

### Find an error

The asterisk has nothing to repeat. The caret points to character 2,
counting from zero. This diagnostic goes to standard error with exit 2. [C-02]

```console
$ python -m sisyphus check "a|*b"
error: syntax: nothing to repeat
  a|*b
    ^ position 2
```

### Find a slow pattern

The attack is a Python expression in `n`: more pumps, more steps. The table
is the reference matcher's step count at each `n`. A vulnerable pattern
exits 1. [C-21]

```console
$ python -m sisyphus check "(a+)+$"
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

`\s+$` in search mode is `POLYNOMIAL`, degree 2; with
`--fail-on exponential` it exits 0. `^\w+@\w+\.com$` is `LINEAR` and exits
0. `--json` adds the witness as `prefix`, `pumps`, `suffix` and a `python`
expression. [C-22]

Scan a project with `python -m sisyphus scan PATH`. It parses `*.py`
files with `ast` and never runs them, checks every constant pattern passed
to an `re` function, and lists patterns built at run time as dynamic. Each
finding is printed as `path:line:column` with its verdict. It follows
`import re as r` and `from re import compile` aliases. [C-24] [C-27]

The incident corpus holds 22 regexes copied from real advisories and
outages, each with its source URL. None is called `LINEAR`; 16 are found
vulnerable and 6 use constructs outside the dialect and are rejected by
name. [C-25]

The safe corpus holds 62 patterns that must be `LINEAR`, among them
shapes that naive checkers flag, such as `(a+b)+` and `(\w+\.)*\w+`. All
62 are proved linear, and each is also measured at lengths n and 4n on the
reference matcher. [C-26]

Add `--confirm` to time the attack on this machine's own `re` module, each
run in a child process with a 5 second timeout. The timings are reported as
measurements and never change the verdict. [C-23]

### Read the compiled pattern

The interval `[1,3)` covers the two letters inside the parentheses.
The two `SAVE` instructions record the ends of the capture. The last
instruction counts toward the program size. A complete listing exits 0. [C-12]

```console
$ python -m sisyphus explain "(ab)"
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

### Use the prompt or a script

- Run `python -m sisyphus` to enter raw patterns. Use `:help` for commands,
  `:mode match` to change the mode and `:quit` to leave. [C-03]
- Give `check` one positional pattern, `--stdin` or `--pattern-file FILE`.
  The last two read UTF-8 and remove one final line ending. Add `--json` for
  one object on standard output, including for pattern rejections. [C-04]
- A decoding failure goes to standard error even with `--json`. It reports
  a byte offset. Regex diagnostics use character offsets. [C-06]

### Explore interactively

```sh
python -m sisyphus tui
python -m sisyphus playground
```

The first command opens the prompt with a green-to-yellow banner (plain ASCII without colour). It scales down
to fit your terminal, uses plain text with redirected output or a nonempty
`NO_COLOR` and restores the screen when you leave. Type `:quit` to exit. [C-17]

For the second command, open the printed address in a browser on the same
computer. Select a tree row to highlight the source span, or read the exact
program alongside the tree. The editor preserves a trailing newline. It uses
the local Python process and bundled assets. Stop it with Ctrl-C in the
terminal. [C-18]

The compatibility examples compare the local Python compiler with the
Sisyphus dialect. For case-insensitive and scoped flags, atomic groups and
possessive quantifiers, the page shows the compiler's answer alongside the
dialect rejection. It never runs a match. [C-19]

## Try the edge cases

| Input | What the tests check |
|---|---|
| Empty | An empty argument, an empty file and empty stdin give the same pattern. [C-05] |
| Malformed | A syntax error keeps its position across input sources. [C-04] |
| Huge | A bounded read stops early. When the complete pattern is unavailable, JSON uses `null`. [C-07] |
| Ambiguous | Brackets, braces and numeric escapes are checked against Python's regex compiler. [C-08] |

## Limits

The limits are 10,000 characters, 200 nested groups and 20,000 compiled
instructions. Errors name the limit reached. [C-09]

The [dialect](docs/03-regex-dialect.md) excludes backreferences, lookahead,
lookbehind, conditionals, possessive quantifiers, atomic groups, scoped flags,
case-insensitive matching and `\z`. [C-10] The CLI takes text patterns.
The source scanner, bytes patterns, performance assessments, host confirmation
and automaton size display remain outside this preview. See the
[product spec](docs/02-product-spec.md) for the intended interface.

## How to check the results

The [recorded run](docs/evidence/validation.json) used CPython 3.14.7 and
seed `20261219`. All 1,340 tests passed on each of the
[18 CI configurations](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50608198026). [C-15]

| Check | Independent reference |
|---|---|
| Syntax and report encoding | 600,000 extended comparisons across printable, metacharacter and Unicode inputs. CPython supplies syntax results, with [documented exceptions](tests/support.py). [C-11] [C-15] |
| Matching and captures | 60 [bounded formats](corpus/formats.json), each with a match and a near miss verified by `re.fullmatch`. [C-13] |
| Character classes | All 1,114,112 code points for each of `\d`, `\s` and `\w` in Unicode and ASCII modes, compared with `re`. [C-14] |
| Program and display | Hand-compiled instruction counts, fixed report records and byte comparisons across process hash seeds. [C-11] [C-12] |

To repeat the suite and the extended syntax comparisons, run
`python -m tools.evidence --deep`. It writes progress to standard error
and the JSON record to standard output after all checks pass. [C-15]
The [ledger test](tests/test_claims_ledger.py) resolves the claim markers
in this README against the tests collected by `unittest`. [C-16]

**Mutation check.** Run `python -m tools.mutate` to try eight fixed edits
in a temporary copy. The [first run](docs/evidence/mutations-initial.json)
caught seven. The remaining change abbreviated a character set one interval
too early. After adding a regression test, the
[repeat run](docs/evidence/mutations.json) caught all eight (100%).
This sample covers the terminal, listings, input and report formatting.
It measures no part of the performance analysis. [C-20]

## Design decisions

- Pattern positions refer to the original text so escaping a character for
  display preserves the location of a diagnostic. [C-06] [C-12]
- The parser and compiler have separate tests. The report renderer takes a
  fixed result so a formatting change can be checked independently. [C-11]
- Input size is bounded before compilation and the instruction count is
  checked separately. A short pattern and a small program are different
  constraints. [C-07] [C-09]

See the [architecture](docs/05-architecture.md), [test plan](docs/06-test-plan.md)
and [MIT license](LICENSE).

## AI use

Junaid Ahamed chose the project and made the scope and interface decisions.
Claude Code helped research the contest, plan the design and write most of the
core code, tests and documentation. Codex wrote the CLI validation, prompt,
report formatting, syntax listing, new tests, format examples, evidence tool,
terminal and browser interfaces, mutation sample and README. It also
prepared the captioned replay from a clean checkout. The
[AI usage log](docs/11-ai-usage-log.md) records the checks and outstanding
human review.
