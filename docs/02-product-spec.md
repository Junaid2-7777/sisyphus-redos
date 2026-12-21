# Product spec

What Sisyphus does, seen from the outside. How it works inside is in
[05-architecture.md](05-architecture.md). Why its answers are right is in
[04-theory.md](04-theory.md).

## 1. The problem

Most regex engines, including Python's `re`, match by backtracking: they try one way of
matching, and when it fails they go back and try the next. For some patterns the number
of ways grows explosively with the length of the input. `(a+)+$` against thirty `a`s
followed by `!` makes CPython try about a billion paths before it gives up.

An attacker who controls the input can use this to pin a CPU. This is regular expression
denial of service, ReDoS. It has taken down large sites: the incidents we plan to use as
test fixtures are listed in [06-test-plan.md](06-test-plan.md) section 6.

Existing checkers mostly pattern-match on risky shapes such as nested quantifiers. They
raise false alarms and miss real problems, and they give the reader nothing to verify.

## 2. What Sisyphus promises

For a regex written in the supported dialect ([03-regex-dialect.md](03-regex-dialect.md)):

1. **A LINEAR verdict is a proof.** If Sisyphus says LINEAR, no input of any length can
   make the reference matcher take more than a constant times `length + 1` steps. The
   argument is in [04-theory.md](04-theory.md) section 6.
2. **An EXPONENTIAL or POLYNOMIAL verdict is a measurement.** Sisyphus never reports a
   vulnerability from the shape of the pattern alone. It builds a concrete attack
   string, runs it at several lengths on its own instrumented matcher, and reports the
   verdict only if the measured step counts actually grow that way.
3. **When it cannot do either, it says UNPROVEN.** No guessing in either direction.
4. **Anything outside the dialect is rejected by name**, with the position in the
   pattern. Sisyphus never silently ignores a construct it does not model.
5. **It never hangs and never crashes on any input.** All work is bounded by explicit
   counters. Hitting a bound is a clean, named outcome.

The "reference matcher" is a backtracking matcher inside Sisyphus that mirrors CPython's
matching rules and counts every step. Its match results are tested against CPython's
`re` on every supported construct. See [04-theory.md](04-theory.md) section 2 for why a
reference matcher is used and what the link to real engines is.

## 3. Outcomes

Every pattern ends in exactly one of these.

| Outcome | Meaning | Carries |
|---|---|---|
| `LINEAR` | Proven safe: steps are bounded by a constant times input length | Nothing further |
| `POLYNOMIAL` | Measured growth of `n^k`, with `k >= 2` | Degree `k`, attack string, measurements |
| `EXPONENTIAL` | Measured growth that multiplies with each extra pump | Growth ratio, attack string, measurements |
| `UNPROVEN` | Neither proven linear nor measured super-linear | Reason, and the first candidate tried with its measurements, if any. Reasons: `analysis budget` (an analysis limit was hit), `too many paths` (finitely ambiguous, but some string has more than `MAX_LINEAR_PATHS` paths, open question T7), `no witness` (no candidate attack string, or none showed the growth), `measurement budget` (the step budget ended a measurement before it could fit: the total ran out, a run hit its limit while the steps were still growing faster than linearly, or the series stopped short of a widened counted loop's bound) |
| `REJECTED: syntax` | Not a valid Python regex | Message, position |
| `REJECTED: unsupported` | Valid Python regex using a construct Sisyphus does not model | Construct name, position |
| `REJECTED: too large` | A limit on the pattern itself was hit: length, group nesting depth or compiled program size | Which limit, the value reached and the maximum |

`check`, the prompt and `scan` report these outcomes from `verdict.decide`. On the
sourced incident corpus none is `UNPROVEN` and none `LINEAR` (docs/10 section 11); on
the safe corpus all 62 are `LINEAR`. Keep `UNPROVEN` distinct from `LINEAR`.

## 4. Match modes

How a regex is called changes its cost. `\s+$` is linear with `re.fullmatch` and
quadratic with `re.search`, because `search` retries from every starting position.

| `--mode` | Models | Used by the scanner for |
|---|---|---|
| `search` (default) | `re.search`: may start anywhere | `search`, `findall`, `finditer`, `sub`, `subn`, `split` |
| `match` | `re.match`: must start at position 0 | `match` |
| `fullmatch` | `re.fullmatch`: must cover the whole string | `fullmatch` |

`search` is the default because it is the most common call and the worst case.

## 5. Commands

All commands run from a fresh clone with no install step:

```
python -m sisyphus <command> [options]
```

### 5.1 `check`

Analyse one pattern.

**Status.** `check` and the prompt run the full decision procedure
(`verdict.decide`) and print the witness. `--confirm` times the attack on
the host `re` (section 10 of the theory). `--max-steps N` sets the step
budget of each measurement run; the total budget is unchanged.

With `--confirm`, the JSON `confirmation` key is
`{"engine": "CPython 3.x.y", "runs": [{"n", "seconds", "timed_out"}], "reproduced": bool}`,
and null for a verdict with no attack.

```
python -m sisyphus check PATTERN
python -m sisyphus check --stdin            # pattern read from standard input
python -m sisyphus check --pattern-file F   # pattern read from a file
```

| Option | Default | Meaning |
|---|---|---|
| `--mode {search,match,fullmatch}` | `search` | See section 4 |
| `--flags LETTERS` | none | Any of `a`, `m`, `s`, `u`, `x`. `u` is accepted and ignored. `i` is rejected as unsupported in version 1 unless tier 2 lands |
| `--confirm` | off | Also run the attack on this machine's `re` module and report what happened |
| `--json` | off | Machine-readable output, schema in section 8 |
| `--fail-on {polynomial,exponential}` | `polynomial` | Lowest severity that makes the exit code 1 |
| `--max-steps N` | 500,000 | Step budget for each measurement run |
| `--no-color` | auto | Colour is used only on a terminal and never when `NO_COLOR` is set |

`--stdin` and `--pattern-file` exist because shell quoting mangles regexes, most of all
on Windows. With `--stdin` and `--pattern-file`, exactly one trailing newline is removed
and nothing else is touched. The input is strict UTF-8. LF, CRLF and a final lone CR
each count as one line ending. An invalid byte is reported by its zero-based offset.
The reader allows four bytes per character plus CRLF and reads one extra byte to
detect overflow. If it stops there, the error gives a lower bound on the length.
Give all flag letters together. A second `--flags` is a usage error so it cannot
silently replace the first. For a pattern beginning with a dash, put `--` before
the pattern, after all options.

### 5.2 Interactive prompt

`python -m sisyphus` with no arguments opens a prompt:

```
sisyphus 1.0.0  (type a regex, or :help, :mode search|match|fullmatch, :quit)
pattern>
```

Each line is taken as a raw pattern, with no shell in the way. This is the path we expect
judges to use for their own inputs. End of input (Ctrl-D, Ctrl-Z) and Ctrl-C exit cleanly
with code 0.

A blank line is an empty pattern. An unrecognised colon prefix is part of the
pattern. A bad mode leaves the previous mode selected. After a rejected line
the prompt continues if it read that whole line. If the byte bound in section
5.1 stopped the read, the prompt exits with code 2 to avoid treating part of
the rejected line as another request.

The prompt has the same validation scope as `check` in section 5.1.

### 5.3 `scan`

Find every regex in Python source files and check each one. Built 20 December.
Columns count characters from 1. JSON is one object with `results` (each a `check`
object preceded by `path`, `line`, `column`, `call`), `dynamic`, `skipped`,
`file_limit_reached` and `files` (the number of Python files read). A flag outside the dialect, such as `re.I`, gives a `REJECTED`
result by name; `re.L` and non-constant flags make the call dynamic.

```
python -m sisyphus scan PATH [PATH ...]
```

- Walks directories for `*.py`. Skips `.git`, `node_modules`, `__pycache__`, `venv`,
  `.venv`, `build`, `dist`.
- Parses each file with the standard `ast` module. Nothing is executed or imported.
- Finds calls to `re.compile`, `re.search`, `re.match`, `re.fullmatch`, `re.findall`,
  `re.finditer`, `re.sub`, `re.subn`, `re.split` whose pattern argument is a string
  constant (including adjacent string literals joined by the parser).
- Reads flags when they are constants such as `re.M | re.S`.
- Picks the match mode from the function called. `re.compile` is treated as `search`.
- Patterns built at run time (variables, f-strings, concatenation with names) are
  counted and listed as "dynamic, not analysed". They are never guessed at.
- A file that does not parse, cannot be decoded or cannot be read is reported with its
  reason and skipped. The scan continues.
- Output is one line per finding, `path:line:column`, then a summary table.

Options: `--json`, `--fail-on`, `--exclude GLOB` (repeatable), `--strict` (see exit codes).

Tier 2, built 20 December: `import re as r` and `from re import compile, M` aliases are followed. A name that the file also binds another way (assignment, `def`, argument, another import) is not followed, since it may not be `re`.

### 5.4 `explain`

Show what Sisyphus understood: the parsed tree, the compiled program, and the size of
the automaton. For debugging and for curious readers.

```
python -m sisyphus explain PATTERN
```

**Current build.** The tree and exact instruction listing are available.
Tree spans are zero-based character offsets with an exclusive end. Ranges
use inclusive endpoints. Sets larger than four intervals show their interval
count. Program addresses start at zero. Exit 0 means the listing was printed,
and 2 means a usage or pattern error. This command does not run the pattern.
After the listing, one line per mode gives the analysis automaton's state count, or says that it is over its limit.

### 5.5 Global

`--version` prints the version and the Python version. `--help` on any command prints
usage. Unknown options and missing arguments print a one-line error plus usage to
standard error and exit with code 2.

## 6. Exit codes

| Code | `check` | `scan` |
|---|---|---|
| 0 | `LINEAR`, or a verdict below `--fail-on` | No finding at or above `--fail-on` |
| 1 | Verdict at or above `--fail-on` | At least one finding at or above `--fail-on` |
| 2 | Usage error, or the pattern was rejected (syntax, unsupported, too large) | Usage error, or no path could be read |
| 3 | `UNPROVEN` | With `--strict`: something was `UNPROVEN`, rejected or unreadable, and nothing reached code 1 |

Without `--strict`, `scan` lists rejected and unproven patterns in its summary and does
not let them change the exit code. Code 1 always wins over code 3.

Results go to standard output. Errors and diagnostics go to standard error. A closed
output pipe (`| head`) ends the program quietly with no traceback.

## 7. Text output

Illustrative layout. The numbers below are placeholders to show the shape, not measured
values. Real numbers will come from the tool.

```
$ python -m sisyphus check "(a+)+$"

pattern   (a+)+$
mode      search
verdict   EXPONENTIAL

the boulder (attack string)
  prefix    ''
  pump      'a'      repeated n times
  suffix    '!'
  python    'a' * n + '!'

the hill (steps taken by the reference matcher)
  n = 10      <steps>   #
  n = 11      <steps>   ##
  n = 12      <steps>   ####
  n = 13      <steps>   ########
  growth    steps double with each extra 'a'   (ratio <r>, <k> of <k> points fit)

why
  (a+)+$
   ^^       the inner loop can take the next 'a'
  ^^^^^     or the outer loop can start a new round with it
  Both are legal, so every 'a' doubles the number of ways to match.

exit code 1
```

With `--confirm`, one more block:

```
confirmed on this machine (CPython 3.14.7)
  n = 22    0.46 s
  n = 24    1.90 s
  n = 26    timed out after 5 s
  reproduced: yes
```

When the host engine does not blow up, the block says `reproduced: no` and explains that
the verdict describes backtracking matchers in general and this engine avoided it. The
verdict itself is not changed, because it is a statement about the reference matcher.

Rules for the text output:

- No colour and no Unicode box characters unless standard output is a terminal that
  supports them. Plain ASCII otherwise, so Windows consoles and log files stay readable.
- Attack strings are printed as Python string literals so they can be pasted.
- Non-printable and non-ASCII characters in attack strings are shown escaped.
- Step counts use thousands separators.

## 8. JSON output

One JSON object per `check`, or one object with a `results` array for `scan`. Keys are
always present and always in this order. Output is byte-identical for identical input,
with no timestamps and no machine-specific paths, except inside `confirmation`.
That key is null unless confirmation was requested.

```json
{
  "schema_version": 1,
  "tool_version": "1.0.0",
  "pattern": "(a+)+$",
  "mode": "search",
  "flags": "",
  "outcome": "EXPONENTIAL",
  "degree": null,
  "growth_ratio": 2.0,
  "witness": {
    "prefix": "",
    "pumps": ["a"],
    "bridges": [],
    "suffix": "!",
    "python": "'a' * n + '!'"
  },
  "measurements": [
    {"n": 10, "length": 11, "steps": 0}
  ],
  "explanation": {
    "summary": "two ways to match the same character",
    "spans": [[1, 3], [0, 5]]
  },
  "error": null,
  "confirmation": null
}
```

For rejected patterns, `outcome` is `"REJECTED"`. The `pattern` key holds
the exact input when available. Only a stream stopped at the byte bound in
section 5.1 has `pattern` set to null. An empty string denotes an actual empty
pattern. A syntax rejection has the following `error` object.

```json
{"kind": "syntax", "message": "nothing to repeat", "position": 2, "feature": null, "limit": null}
```

`kind` is one of `syntax`, `unsupported`, `too_large`. The schema is frozen at
`schema_version` 1 for the contest and covered by tests.

## 9. Limits

Every limit is a named constant and has a test at the boundary. None of them is a time
limit, so behaviour is the same on a fast and a slow machine. What hitting one means
depends on what it bounds:

- A limit on the pattern itself (length, nesting, compiled program size) produces
  `REJECTED: too large` with the limit's name and value.
- A limit on the analysis (marked *analysis* below) means the pattern was fine but the
  analysis could not finish: the outcome is `UNPROVEN` with the reason
  `analysis budget`, never `LINEAR`. The one exception is the counted repeat copies:
  past them a loop whose body cannot match the empty string is widened and the analysis
  goes on, and only a loop whose body can ends `UNPROVEN`.
- The analysis limits count work, not only size: every loop in the analysis is either
  bounded by a size limit or charged to a work limit, one unit per iteration, so that
  each work limit bounds time. The times given are measured on one machine for the
  costliest kind of unit, and are a guide, not a promise: some units cost more than
  others, and the costliest patterns found so far take up to about 7 seconds per mode
  to reach a limit ([12-open-questions.md](12-open-questions.md) T9).
- The measurement limits end measurement early: `UNPROVEN` with the reason
  `measurement budget` ([05-architecture.md](05-architecture.md) section 5.7).
- The scan file size skips the file, with a note.

| Limit | Default | Why it exists |
|---|---|---|
| Pattern length | 10,000 characters | Bounds parser work and memory |
| Group nesting depth | 200 | The parser is iterative, but the tree walkers need a bound |
| Compiled program size | 20,000 instructions | Bounds matcher and analysis memory |
| Counted repeat expanded in analysis (*analysis*) | 64 copies, then widened | See [05-architecture.md](05-architecture.md) section 6.3 |
| Analysis program size (*analysis*) | 20,000 instructions, the same constant `MAX_PROGRAM_SIZE` as the compiled program size | Written-out copies can make it larger than the exact program |
| Automaton states (*analysis*) | 4,000 | Bounds the pair product to 16 million entries at worst |
| Pair-product nodes explored (*analysis*) | 2,000,000 | Bounds the exponential test |
| Triple-product nodes explored (*analysis*) | 2,000,000 | Bounds the polynomial test |
| Product search steps (*analysis*) | 2,000,000 | Bounds the work at the product nodes, which the node limits do not: one step per combination of transitions tried, and one per check of what a node's states read. About 2.5 seconds at most |
| Steps per measurement run | 500,000 | Bounds the time to produce a verdict |
| Total measurement steps per pattern | 5,000,000 | Same. Roughly a few seconds of pure Python at worst |
| ε-paths from any one point (*analysis*) | 2,000 | Bounds automaton construction on patterns built from nested empty alternatives |
| ε-walk steps (*analysis*) | 1,000,000 | Bounds the length of those paths, summed over every walk of one automaton: one step per instruction, and one more per loop the path carries after an instruction that changes them. About 2.5 seconds at most |
| Automaton transition checks (*analysis*) | 500,000 | Bounds building the transitions of `T`: one check per state and ε-path end considered. Also bounds the number of transitions, which later passes walk. About 1.5 seconds at most |
| Character set work (*analysis*) | 5,000,000 | Bounds intersections and unions of character sets, which walk the sets' intervals: one unit per interval of each operand, per automaton built and per ambiguity test, and one per interval of a set compared with an equal one the first time it is met. A Unicode class such as `\w` has 771 intervals. About 1.5 seconds at most |
| Cached set intervals | 500,000 | Not an outcome: bounds the memory of remembered intersections. Past it, new results are worked out again each time, and charged again |
| Candidate attack strings tried | 20 | Bounds measurement work |
| Alphabet atoms (*analysis*) | 256 | Bounds the characters the witness and path searches try at each step ([05-architecture.md](05-architecture.md) section 5.4) |
| State set search steps (*analysis*) | 5,000,000 | Bounds the path-count search behind `LINEAR` and the prefix, pump and suffix searches: one step per configuration expanded on one character, plus one per transition and accept of its states |
| Paths on one string for `LINEAR` | 100 | Not a budget: a finitely ambiguous pattern with more paths than this on some string is `UNPROVEN` with reason `too many paths` (open question T7) |
| Attack string length | 500,000 characters | Ends a measurement series: longer strings are not built |
| Scan file size | 5 MiB | Larger files are reported and skipped |
| Scanned files | 100,000 | The walk stops and the report says so |

## 10. Out of scope for this version

Stated in the README under "Limits", each with a test proving the clean rejection.

- Backreferences, lookahead, lookbehind, conditional groups.
- Possessive quantifiers and atomic groups, unless tier 2 lands.
- Case-insensitive matching, unless tier 2 lands.
- Bytes patterns and the `LOCALE` flag.
- Regex dialects other than Python's.
- Scanning languages other than Python.
- Automatic rewriting of a vulnerable pattern. The "why" block explains the cause. Fixes
  are left to the reader, because an untested rewrite would be an untested claim.

## 11. Tiers

| Tier | Contents | Rule |
|---|---|---|
| 1 | Parser, reference matcher, linear proof, exponential and polynomial detection with measured witness, `check`, interactive prompt, JSON, exit codes, full test suite | Must ship |
| 1b | `\b` and `\B`, `scan`, `--confirm`, `explain` | Ship unless a tier 1 item is still red at milestone M4 |
| 2 | `IGNORECASE`, scoped flags, possessive and atomic, import-alias tracking, exact polynomial degree with multiple pumps, mutation run, browser playground, terminal interface (section 13) | Only after everything above is green and documented |

A tier 2 feature that is not finished is removed, not shipped half-working.

## 12. Distribution on PyPI

Status 21 December: version 0.1.0 is published as https://pypi.org/project/sisyphus-redos/.
A fresh clone still needs no install step: every command runs as `python -m sisyphus`.
Installing from PyPI adds the `sisyphus` command:

```
pipx install sisyphus-redos      # or: pip install sisyphus-redos
sisyphus check '(a+)+$'
```

- **Distribution name `sisyphus-redos`.** The name `sisyphus` is taken on PyPI by an
  unrelated project (open question Q9). `sisyphus-redos` matches the repository and is
  already the `name` in `pyproject.toml`.
- **Command name `sisyphus`.** The command a package installs is set by
  `[project.scripts]`, independently of the distribution name, so users still type
  `sisyphus`.
- **Import name `sisyphus`.** Unchanged, so `python -m sisyphus` keeps working after an
  install. `pipx` puts each tool in its own environment, which avoids any clash with
  another package that also imports as `sisyphus`.

How the release was made:

1. `cli.console()` is the console-script entry point. It passes `sys.argv[1:]` to
   `cli.main`, which keeps its required `argv` argument.
2. `pyproject.toml` has `[build-system]` (setuptools, used only to build; nothing in
   `sisyphus/`, `tests/` or `tools/` imports it), `[project.scripts]` and the `web/`
   playground files as package data.
3. The wheel was built and installed into a fresh virtual environment on Windows, where
   `sisyphus --version` and `sisyphus check "(a+)+$"` worked. A CI job that does the same
   on all three operating systems is not built yet.
4. Upload uses PyPI trusted publishing: `.github/workflows/publish.yml` runs on a `v*`
   tag, runs the test suite, builds, and uploads through GitHub's OIDC identity. No token
   exists, so none can leak into the repository or CI logs. The PyPI side (project
   `sisyphus-redos`, workflow `publish.yml`, environment `pypi`) is registered on the
   owner's account.
5. To release again: raise `__version__` and `pyproject.toml` together, then push a new
   `v*` tag.

## 13. Terminal interface (tier 2)

Colour layout, added 21 December at the owner's request: when standard output is a
colour-capable terminal, the bare `sisyphus` command prints the banner in place (no
temporary screen) and then the prompt. The banner lettering blends from green
(92,170,40) to yellow (242,196,0) left to right, in solid blocks when the console can
encode them, with an olive drop shadow, and doubled in width from 96 columns. Below it,
panels framed in box-drawing characters (ASCII frames on a legacy code page): SESSION
(mode, engine, step budgets, what each verdict means) and TRY THESE (four example
patterns with the verdict each gets). Each verdict prints as a VERDICT panel (outcome
badge, pattern, mode, attack, plain-language meaning, exit code, and a running session
tally in its frame) and, when measured, a REFERENCE MATCHER panel with a bar per run
scaled to the largest step count. A Windows console, which sets no `TERM`, gets colour
once ANSI processing is switched on. Without colour, every byte of output is as before.

The owner requested Tier 2 work on 20 December. `python -m sisyphus tui`
opens on the banner and uses the same prompt and verdicts as `check`.
Capable terminals switch to a temporary screen. Quit, EOF and Ctrl-C restore
the previous screen. Redirection, a nonempty `NO_COLOR`, a dumb terminal
or a failed console setup select plain ASCII output.

**Banner.**

- The logo in [`ascii-art.txt`](../ascii-art.txt): 50 rows, 150 columns (the
  drawing itself 134, after a 16-column left margin), made only of the
  ASCII characters `space # % * + - . : = @`.
  Made by the owner with https://www.ascii-magic.com/ (open question Q10).
- Below it, the word SISYPHUS in five-row ASCII lettering.
- Colour: a yellow gradient.

**Rules it must keep.**

- **No `curses`.** The Windows build of Python does not include it ("The Windows version
  of Python doesn't include the curses module",
  https://docs.python.org/3/howto/curses.html, read 19 December 2026; `import curses`
  fails with `No module named '_curses'` on CPython 3.14.7 for Windows, measured the
  same day). The replacement it names, `windows-curses`, is a third-party package, which
  the standard-library rule forbids. The interface writes ANSI escape sequences itself.
- **Colour on Windows.** The Windows console acts on these sequences only after
  `ENABLE_VIRTUAL_TERMINAL_PROCESSING` is set with `SetConsoleMode`
  (https://learn.microsoft.com/en-us/windows/console/console-virtual-terminal-sequences,
  read 19 December 2026); `ctypes` can do that. The same page lists the 24-bit colour
  sequence `ESC[38;2;<r>;<g>;<b>m` used for the gradient.
- **Plain fallback.** No colour when standard output is not a terminal, when the
  `NO_COLOR` environment variable is present and not empty (https://no-color.org/, read
  19 December 2026), or when the console refuses virtual terminal mode. The banner is
  then printed as plain ASCII, which any code page can show.
- **Narrow terminals.** The full logo needs 150 columns by 60 rows.
  At least 47 columns by 9 rows gives the lettering alone. Smaller screens
  get the plain word, or the initial when fewer than eight columns fit.
- **No new answers.** The interface shows the same verdicts, witnesses and escaped attack
  strings as `check`, and leaves `check`, `scan`, the JSON output and the exit codes
  unchanged.
- **Tests.** The banner with and without colour, with `NO_COLOR`, with output that is not
  a terminal, and at a narrow width, each against expected text written by hand.

## 14. Local browser playground

Run `python -m sisyphus playground`. Open the printed loopback address on the
same computer. Ctrl-C in the terminal closes the server. It uses Python's
standard library and three bundled assets. It needs no downloaded runtime.

The editor takes one raw pattern, including any trailing newline. The
10,000-character input limit also applies here. Inspect uses the same
compiled listing as `explain`. The two panels page independently in groups
of 100. Selecting a tree row highlights its half-open source span, including
when a character needs two UTF-16 units in the browser.

When a pattern is rejected for case folding, scoped flags, atomic groups
or possessive quantifiers, the playground also asks the local `re.compile`
whether it accepts the syntax. That note is separate from the Sisyphus
result. Neither the CLI nor the playground accepts these features in the
Sisyphus dialect. There is no matching or performance evaluation here.
