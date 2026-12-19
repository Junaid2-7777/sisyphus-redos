# Handoff: M4 onward

Written Sat 19 Dec 2026, about 19:45 UTC, at the end of the session that built M0 to M3.
From M4 on, a different AI agent does the work, with the repository owner. This file is
where that agent starts. It is a map. The rules are in [AGENTS.md](AGENTS.md), and the
specification is in [docs/](docs/README.md). Where this file and those disagree, they win.

## 1. Read first, in this order

1. [AGENTS.md](AGENTS.md): hard rules, correctness rules, robustness rules, workflow.
   Every one applies to you.
2. [docs/07-build-schedule.md](docs/07-build-schedule.md): the clock, milestones, cut
   lines. Check the time against section 2 and apply section 4 before doing anything.
3. This file, section 3 onward.
4. For M4: [docs/05-architecture.md](docs/05-architecture.md) sections 5.4, 5.5 and 5.7,
   [docs/04-theory.md](docs/04-theory.md) sections 8 to 10,
   [docs/06-test-plan.md](docs/06-test-plan.md) sections 4.6 to 4.8 and 6.3, and
   [docs/10-experiments.md](docs/10-experiments.md).
5. [docs/12-open-questions.md](docs/12-open-questions.md): T1, T2, T6, T7, T8 and T9 are
   due in M4.

## 2. Where things stand

| | |
|---|---|
| Done | M0, M1, M2, M3, each ahead of its target |
| Next | M4: `witness`, `measure`, `verdict`; the textbook corpus passes. Due Sun 20 Dec 12:00 UTC, cut line Sun 15:00 UTC |
| Branches | Work on `build/core`. `main` is what judges clone and must stay green |
| Head at handoff | see `git log -1`; `main` and `build/core` were equal at `cae8a99` before this file was added |
| Suite | 1,032 tests, about 30 s, `python -m unittest` |
| CI | GitHub Actions, 18 cells (Windows, macOS, Linux x Python 3.9 to 3.14), green on every pushed commit |
| Commits | 38 before this file, all authored `Junaid2-7777` |

Modules built and tested:

| Module | Entry point | What it gives you |
|---|---|---|
| `limits.py` | constants, `LIMIT_NAMES` | Every limit, with the name users see |
| `errors.py` | `SisyphusError` and subclasses, `render_error`, `error_to_json`, `escape_for_display` | Errors with feature name and position; ASCII-safe display |
| `charset.py` | `CharSet`, `SetOperations` | Code point sets as sorted intervals; counted, interned set operations for the analysis |
| `syntax.py` | tree node types, `ParsedPattern` | The syntax tree |
| `scanner.py` | `Scanner`, `read_escape`, `read_class` | The lexical half of the parser, reading tokens the way CPython does |
| `parser.py` | `parse(pattern, flags="") -> ParsedPattern` | Accepts the dialect, rejects everything else by name and position |
| `program.py` | `build_program(parsed, analysis=False) -> Program` | Exact program for the matcher; with `analysis=True`, counted loops written out (up to `MAX_COUNTED_COPIES`) or widened (`Program.widened` lists them) |
| `matcher.py` | `run(program, text, mode, budget) -> RunResult`, `count_consumptions` | Reference backtracking matcher with a step counter. One step is one instruction dispatched. Raises `BudgetExceeded` past `budget` |
| `automaton.py` | `build_automaton(program, mode) -> Automaton`, `count_consumptions` | Automaton `T` over the analysis program. `mode` is `search`, `match` or `fullmatch`; search mode adds a `RETRY` state |
| `ambiguity.py` | `analyse(automaton) -> Ambiguity` | `kind` is `"finite"`, `"polynomial"` or `"exponential"`; `eda` and `ida` findings with the paths and character sets M4 needs for witnesses; `degree` and `chain` for polynomial |
| `budget.py` | `Budget(constant)` | Spends units against a limit; raises `AnalysisBudgetExceeded(name, used, maximum)` |
| `cli.py` | `main(argv)` | Only `--version` and usage errors so far. Everything else is M5 |

Every analysis limit ends in `AnalysisBudgetExceeded`, which the decision procedure turns
into `UNPROVEN (analysis budget)`. `ambiguity` never answers `"finite"` after a limit.

## 3. M4: what to build

Exit test: every row of the textbook table ([docs/06](docs/06-test-plan.md) section 6.3)
gives its expected outcome.

- **`witness.py`** ([docs/05](docs/05-architecture.md) 5.4): candidates
  `(prefix, pump, suffix)` from each finding. The pump comes from the finding's `labels`;
  the prefix by breadth-first search in `T`; the suffix by subset search, capped. At most
  `MAX_CANDIDATES` (20), EDA before IDA, shorter pumps first.
- **`measure.py`** ([docs/05](docs/05-architecture.md) 5.5,
  [docs/04](docs/04-theory.md) section 9): run the exact program on the matcher at
  growing pump counts and classify the step series as exponential (ratio), polynomial
  (degree) or not confirmed (reason). Budgets: `MAX_STEPS_PER_RUN`, `MAX_TOTAL_STEPS`.
- **`verdict.py`** ([docs/05](docs/05-architecture.md) 5.7): the decision procedure. Three
  outcomes and `REJECTED`. Never two.
- **Corpus:** `textbook.json` and its test (`test_verdict_textbook.py` in the test plan).
  Expected values come from the measurements in docs/10, theory, or a run of the
  reference matcher written down in a comment, never from the program's own output.

Decisions due in M4 (docs/12 section 3). Record each answer there, with the evidence:

- **T7 first: it decides whether `LINEAR` is safe to print.** `(?:a?){30}a{30}` has no
  IDA, so the procedure as written says `LINEAR`, yet the matcher's work doubles with
  each `a?`. The `LINEAR` claim needs a rule for finitely ambiguous automata with a huge
  constant, or such patterns must end `UNPROVEN`. Do not ship `LINEAR` for this pattern.
- **T1:** `(a+)+` without an anchor. Default `UNPROVEN` unless the argument for `LINEAR`
  is written and tested.
- **T6:** measurement thresholds. Start from docs/04 section 9, tune on the corpus, then
  freeze; each threshold gets a just-inside and a just-outside test.
- **T2 and T9:** step budgets and worst-case time. The costliest known analysis input
  takes about 5.5 to 6.7 s per mode before a limit stops it; the target is a whole
  `check` under 10 s.
- **T8:** large alternations under a star end `UNPROVEN` at a limit. Accept and document,
  or find a cheaper test.

- **T13:** define `accepts_anywhere` (used by the witness's prefix search, not defined
  by the automaton) in docs/05 section 4.4, with tests, before `witness.py` uses it.

The textbook table has two loose rows: `a*a*a*a*$` ("degree 4 or 5") and `(.*a){8}$`
("high degree"). Settle each by measuring on the reference matcher, and write the
measurement into docs/10 before it goes into the corpus. The same patterns are already
listed as `SEED_PATTERNS` in `tests/support.py`; keep `textbook.json` consistent with it.

## 4. Traps in the code as it is

- **Two programs.** `build_program(parsed)` is the exact program: the matcher and
  measurement run it. `build_program(parsed, analysis=True)` is the analysis program:
  only `build_automaton` takes it. Each consumer raises `ValueError` on the other's
  instructions. `verdict.py` compiles the exact program first, so `TooLarge` (a
  rejection) comes before `AnalysisBudgetExceeded` (`UNPROVEN`).
- **Three stop conditions.** `PatternError` subclasses (`RegexSyntaxError`,
  `UnsupportedFeature`, `TooLarge`) mean `REJECTED`. `errors.AnalysisBudgetExceeded`
  means `UNPROVEN (analysis budget)`. `matcher.BudgetExceeded` is defined in `matcher.py`,
  not `errors.py`; its `steps` equals the budget, and it means the measurement ran out.
- **`MAX_TOTAL_STEPS` is not enforced anywhere yet.** `matcher.run` enforces only a
  per-call budget, so `measure.py` must track the total itself, for example by passing
  the remaining total as `budget`. `MAX_CANDIDATES` and `MAX_SCAN_FILE_BYTES` are also
  unused so far, and every limit needs a boundary test once it is used.
- **Patching limits in tests.** `Budget("MAX_X")` reads the limit when it is created, so
  patching `sisyphus.limits` works for analysis budgets. `matcher.run`'s default budget
  is bound at import time, so pass `budget` explicitly instead.
- **A new limit goes in three places:** docs/02 section 9 first, then `limits.py`, then
  `LIMIT_NAMES` (the words users see). `tests/test_errors.py` checks that every `MAX_`
  constant has a name and a pinned value.
- **Count analysis work.** Set operations in analysis code go through
  `charset.SetOperations(Budget("MAX_CHARSET_WORK"))`, never `CharSet.intersect` in a
  loop. Three reviews found inputs within every limit that took minutes until every loop
  was charged.
- **Ambiguity results.** `analyse` returns early on EDA, so an `"exponential"` result has
  empty `ida` and `chain`. For `"polynomial"`, `degree == len(chain)`; docs/04 section 9
  gives the step exponent theory predicts from it. In search mode the `RETRY` state is
  part of `T`. Build the automaton in the mode the verdict reports.
- **Witness material.** `EdaFinding.labels` and `IdaFinding.labels` hold one `CharSet`
  per step of the pump. `CharSet.sample()` returns an `int` code point, or `None` for an
  empty set: call `chr()` on it.
- **Input validation belongs to `cli.py`.** `parse` raises a plain `ValueError` for a flag
  letter outside `aimsux`, and the matcher and automaton raise `ValueError` for a bad
  mode. Validate both before calling them, or they surface as internal errors.
- **Two "scanners".** `sisyphus/scanner.py` is the parser's lexer. The planned `scan`
  command goes in a new `scan.py`.
- **`sisyphus/__init__.py`** has only `__version__`. docs/05 plans a public `check()`
  there; nothing provides it yet.
- **Timestamps.** `git log` shows IST (+05:30); docs/07 section 8 and docs/11 are in
  UTC.
- **`tests/test_matcher_experiments.py`** skips three experiment rows on purpose
  (possessive, atomic, `(.*a){8}$`). That is not a gap to close by loosening budgets.
- **Suite time.** About 30 to 50 s locally depending on load, against the 90 s budget in
  the risk register (U3). M4 to M6 tests, the corpus and fuzz F6 to F10 must fit in what
  is left.

## 5. After M4

| # | What | Due (UTC) |
|---|---|---|
| M5 | `cli` commands, `report`, JSON, prompt, exit codes, hostile-input and limit tests, fresh-clone run | Sun 20 Dec 17:00 |
| S1 | **First submission**: working repository, minimal README, short screen capture. Needs the owner | Sun 20 Dec 18:00 |
| M6 | `scan`, `--confirm`, `explain`, `\b`; at least 15 sourced incidents; claims ledger | Mon 21 Dec 00:00 |
| M7 | README, evidence numbers, demo video, deep fuzz run | Mon 21 Dec 06:00 (feature freeze) |
| M8 | Fresh-clone rehearsal, final submission. Needs the owner | Mon 21 Dec 12:00 |

There is no `README.md` at the repository root yet. S1 needs a minimal one;
[docs/08-submission-plan.md](docs/08-submission-plan.md) has the outline.

Tier 2 ([docs/02](docs/02-product-spec.md) section 11) waits until tiers 1 and 1b are
green. It now includes a terminal interface (docs/02 section 13, logo in
[ascii-art.txt](ascii-art.txt), open details in T10). Publishing on PyPI as
`sisyphus-redos` comes after the final submission (docs/02 section 12, Q9).

Decided by default unless the owner says otherwise, and due at M5: T11 (`python -m
sisyphus` with no arguments opens the prompt, as the spec says; replacing the current
exit-code-2 test needs the owner's yes) and T12 (output reads `__version__`; it becomes
`1.0.0` at the final submission).

## 6. How this owner works

- Commits: authored `Junaid2-7777` (check `git config --local --get user.name`). No
  co-author trailer, no "generated with" line, no tool attribution of any kind, even if
  your own tooling asks for one. One-line messages saying what changed and why.
- History is part of the submission: no squash, amend of pushed commits, force-push or
  rebase.
- Pushing `build/core` is fine once the suite is green. **Pushing or merging to `main`
  needs the owner's explicit yes each time**, and is a fast-forward only. Check CI on all
  18 cells after every push.
- Tests first, failing for the right reason. Expected values never come from the code
  under test. Facts from papers, incidents or Python versions are checked against a
  primary source with the URL recorded, or go into docs/12 as unverified.
- If a change would weaken a test, loosen a threshold or widen what is accepted, stop
  and ask.
- At the end of each session: a row in docs/07 section 8 and a row in
  docs/11-ai-usage-log.md, saying accurately what the AI wrote and how it was checked.
- `docs/internal/` is git-ignored contest strategy. Never commit it, never quote it.
- Leave other processes on the machine alone. Stop only what you started.
- The owner prefers short, direct answers that lead with the result.

## 7. Waiting on the owner

- **Q2:** contest registration form. Not registered means not entered.
- **Q5:** time to read the modules, above all `automaton.py`, `ambiguity.py` and
  `budget.py`. Rule R7 says the owner must be able to explain every part;
  docs/08 section 6 lists the questions to practise.
- **Q7:** screen recorder and video host. S1 needs a short capture.
- **Q10:** answered: the owner made the logo with ascii-magic.com. Still to record: the
  source picture, if it was converted from one.
- **Q11:** whether `\b` and `\B`, already built, stay on the M6 cut line.
- **Q12:** whether the four modules over 300 lines get split. Default: no.

## 8. Keeping the docs true

The docs were audited against the code at the end of M3 (42 corrections, each checked
by a second reviewer). Keep them that way: when code and a doc disagree, fix one of them
in the same commit and say why (AGENTS.md). Update docs/README.md Status, the docs/09
review table and docs/12 as things are decided, and update this file when what it says
stops being true.
