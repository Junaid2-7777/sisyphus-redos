# Handoff

Updated Sun 20 Dec 2026 after the Tier 2 interface work. Work directly on `main`. The rules are in
[AGENTS.md](AGENTS.md), and the
specification is in [docs/](docs/README.md). Where this file and those disagree, they win.

## 0. What this project is for

Sisyphus is a defensive tool, in the family of linters and static analysers. A
developer gives it one of their own Python regular expressions; it says whether that
pattern can be made to run slowly (a known bug class, ReDoS, CWE-1333) so that it can be
fixed before it ships. When the answer is yes, it shows a short input that reproduces
the slowdown, the way a fuzzer reports a crashing input or a failing test reports its
case: the docs call it the *attack string*. It is printed escaped and is only ever run
against the user's own pattern on the user's own machine. Nothing in the project sends
anything over a network or targets any system.

The analysis that finds those inputs (`witness.py`, `measure.py`, `verdict.py`) is
finished and tested. M5 and later are the command line, the report and JSON output, the
interactive prompt, exit codes, file scanning and documentation. The current
CLI validates syntax and size and has an `explain` command. It does not
run the performance analysis. The status below and [README](README.md) describe that distinction.

## 1. Read first, in this order

1. [AGENTS.md](AGENTS.md): hard rules, correctness rules, robustness rules, workflow.
   Every one applies to you.
2. [docs/07-build-schedule.md](docs/07-build-schedule.md): the clock, milestones, cut
   lines. Check the time against section 2 and apply section 4 before doing anything.
3. This file, section 3 onward.
4. For M5: [docs/02-product-spec.md](docs/02-product-spec.md) sections 3 to 9,
   [docs/05-architecture.md](docs/05-architecture.md) sections 5.7 to 5.11 and
   [docs/06-test-plan.md](docs/06-test-plan.md) sections 4.9 onward.
5. [docs/12-open-questions.md](docs/12-open-questions.md) records the M5 decisions
   on T11, T12 and T3.

## 2. Where things stand

| | |
|---|---|
| Done | M0 to M4, each ahead of its target. M4's exit test passes: every textbook row gets its outcome, degree and reason |
| In progress | `check` and the prompt run `verdict.decide` and print the attack; JSON carries the witness; `--confirm` works. `scan` works (`sisyphus/scan.py`). Incident corpus: 22 sourced entries (docs/10 section 11; T15 closed). `--max-steps` and automaton size in `explain` are built. Import aliases (Tier 2) are built. Nothing in the spec is left unbuilt; the 90-second suite target is not met. |
| Branches | Work directly on `main` (the owner's instruction, 19 Dec). `main` is what judges clone and must stay green. `build/core` is kept at the end of M4 and is no longer used |
| Head | see `git log -1` |
| Suite | 1,340 tests with the terminal, playground and mutation runner. Run `python -m unittest`. The [recorded evidence](docs/evidence/validation.json) came from `python -m tools.evidence --deep`. |
| CI | GitHub Actions, 18 cells (Windows, macOS, Linux x Python 3.9 to 3.14). Check the run for the exact pushed commit. |
| Commits | All interface commits use the local `Junaid2-7777` identity. The repository's initial commit predates this workflow. |

Modules built and tested:

| Module | Entry point | What it gives you |
|---|---|---|
| `limits.py` | constants, `LIMIT_NAMES` | Every limit, with the name users see |
| `errors.py` | `SisyphusError` and subclasses, `render_error`, `error_to_json`, `escape_for_display` | Errors with feature name and position; ASCII-safe display |
| `charset.py` | `CharSet`, `SetOperations` | Code point sets as sorted intervals; counted, interned set operations for the analysis |
| `syntax.py` | tree node types, `ParsedPattern` | The syntax tree |
| `scanner.py` | `Scanner`, `read_escape`, `read_class` | The lexical half of the parser, reading tokens the way CPython does |
| `parser.py` | `parse(pattern, flags="") -> ParsedPattern` | Accepts the dialect, rejects everything else by name and position. Rewrites alternations exactly as CPython's parser does (docs/03 section 2.3.1) |
| `program.py` | `build_program(parsed, analysis=False) -> Program` | Exact program for the matcher; with `analysis=True`, counted loops written out (up to `MAX_COUNTED_COPIES`) or widened (`Program.widened` lists them) |
| `matcher.py` | `run(program, text, mode, budget) -> RunResult`, `count_consumptions` | Reference backtracking matcher with a step counter. One step is one instruction dispatched. Raises `BudgetExceeded` past `budget` |
| `automaton.py` | `build_automaton(program, mode) -> Automaton`, `count_consumptions` | Automaton `T` over the analysis program. `mode` is `search`, `match` or `fullmatch`; search mode adds a `RETRY` state |
| `ambiguity.py` | `analyse(automaton) -> Ambiguity` | `kind` is `"finite"`, `"polynomial"` or `"exponential"`; `eda` and `ida` findings with the paths and character sets M4 needs for witnesses; `degree` and `chain` for polynomial |
| `budget.py` | `Budget(constant)` | Spends units against a limit; raises `AnalysisBudgetExceeded(name, used, maximum)` |
| `alphabet.py` | `atoms(automaton)` | Partition of all code points that every set of `T` respects; searches try one character per atom |
| `paths.py` | `most_paths(automaton, atoms, cap)` | Most paths `T` has on one string, or `None` above `cap`; the T7 check behind `LINEAR` |
| `witness.py` | `candidates(automaton, ambiguity, atoms)` | Attack candidates `(prefix, pump, suffix)` per finding, total-failure suffix first, then fallbacks |
| `measure.py` | `StepBudget`, `measure(program, mode, candidate, budget)`, `exponential_fit`, `polynomial_fit` | Runs a candidate on the matcher and classifies the step series |
| `verdict.py` | `decide(pattern, flags="", mode="search") -> Verdict` | The decision procedure: `LINEAR`, `POLYNOMIAL`, `EXPONENTIAL`, `UNPROVEN` (with reason) or `REJECTED` |
| `cli.py` | `main(argv)` | `check` and the prompt call `verdict.decide`; exit 0 LINEAR, 1 vulnerable (per `--fail-on`), 2 rejected, 3 UNPROVEN. `--confirm` calls `confirm.confirm`. |
| `pattern_input.py` | `read_pattern` | Bounded strict UTF-8 input for a whole stream or one prompt line |
| `report.py` | `render_text`, `render_json` | Presentation of supplied results. No generated inputs are displayed. |
| `explain.py` | `explain(pattern)` | Character offsets and exact instruction listing. No automaton size or execution. |
| `tools/evidence.py` | `python -m tools.evidence --deep` | Suite count, interpreter, seed, bounded format count and extended syntax comparisons |
| `tui.py` | `python -m sisyphus tui` | Responsive ASCII banner and a temporary terminal screen around the same prompt |
| `playground.py` and `web/` | `python -m sisyphus playground` | Local source selection, syntax tree and program, with separate host compilation notes |
| `tools/mutate.py` | `python -m tools.mutate` | A fixed sample of eight mutations in a temporary copy, with named detecting tests |

Every analysis limit ends in `AnalysisBudgetExceeded`, which the decision procedure turns
into `UNPROVEN (analysis budget)`. `ambiguity` never answers `"finite"` after a limit.

## 3. M4: what was built

The procedure is docs/05 section 5.7; the measurement rules are docs/04 section 9.
Decisions made in M4, all recorded in docs/12: T1 (unanchored `(a+)+` is `UNPROVEN`,
`no witness`), T6 (thresholds, tightened after the review), T7 (`LINEAR` needs at most
`MAX_LINEAR_PATHS` paths on any string), T13 (accepts-anywhere states).

An adversarial review (docs/10 section 10) found five wrong verdicts and one missed
exponential; each is now a named regression test:

- CPython merges `\d|\w` into one set, so `^(?:\d|\w)+$` is linear. The parser now
  reproduces CPython's three alternation rewrites, checked against CPython's own parse
  on over 33,000 generated patterns (`tests/test_parser_branches.py`).
- A degree 4 or 5 polynomial passed the six-point exponential rule. The ratios must now
  settle: the last at least 1.9 and within 5% of the one before.
- A measured degree above theory's `d + 1` is capped at `d + 1`.
- A polynomial measured below a widened counted loop's bound is not confirmed.
- One candidate stopped by the per-run limit ended all measuring; now only the total
  does.

T14, steep exponentials such as `(a|a|a)+$` that the per-run limit stops before six
points, was decided (b) by the owner: a stopped series may be confirmed on three or
more points whose ratios are all at least 1.9 and settled.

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
- **Step budgets.** `measure.StepBudget` enforces `MAX_STEPS_PER_RUN` and
  `MAX_TOTAL_STEPS` for one pattern; `matcher.run` only knows the budget it is given.
  `MAX_SCAN_FILE_BYTES` is still unused and needs a boundary test once `scan` uses it.
- **`a|b` is not an alternation.** The parser rewrites alternations as CPython does:
  `a|b` is one `Char`, `ab|ac` is `a` then a merged `[bc]`, `a|a` is `a` then two empty
  options. A test that needs a real alternation uses a pattern CPython keeps as a
  `BRANCH` (check with `re._parser.parse(p).dump()`), or a negated class such as
  `[^\x00-\x60\x62-\U0010ffff]` (only `a`), which CPython never merges.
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
- **`decide` assumes valid flags and mode.** It raises `ValueError` for a bad mode or
  flag letter; `cli.py` must validate both first (M5).
- **Input validation belongs to `cli.py`.** `parse` raises a plain `ValueError` for a flag
  letter outside `aimsux`, and the matcher and automaton raise `ValueError` for a bad
  mode. Validate both before calling them, or they surface as internal errors.
- **Two "scanners".** `sisyphus/scanner.py` is the parser's lexer. The `scan`
  command lives in `scan.py`.
- **`sisyphus/__init__.py`** has only `__version__`. docs/05 plans a public `check()`
  there; nothing provides it yet.
- **Timestamps.** `git log` shows IST (+05:30); docs/07 section 8 and docs/11 are in
  UTC.
- **`tests/test_matcher_experiments.py`** skips three experiment rows on purpose
  (possessive, atomic, `(.*a){8}$`). That is not a gap to close by loosening budgets.
- **Suite time.** See the [risk review](docs/09-risk-register.md). All 18 jobs passed at
  `7154aae`. Three macOS cells and the Windows rehearsal took over 90 seconds.
  The iteration counts and runtime target are unchanged.

## 5. After M4

| # | What | Due (UTC) |
|---|---|---|
| M5 | `cli` commands, `report`, JSON, prompt, exit codes, hostile-input and limit tests, fresh-clone run | Sun 20 Dec 17:00 |
| S1 | **First submission**: working repository, minimal README, short screen capture. Needs the owner | Sun 20 Dec 18:00 |
| M6 | `scan`, `--confirm`, `explain`, `\b`; at least 15 sourced incidents; claims ledger | Mon 21 Dec 00:00 |
| M7 | README, evidence numbers, demo video, deep fuzz run | Mon 21 Dec 06:00 (feature freeze) |
| M8 | Fresh-clone rehearsal, final submission. Needs the owner | Mon 21 Dec 12:00 |

The [README](README.md) describes the validation build. The [claims ledger](docs/CLAIMS.md)
and `tests.test_claims_ledger` cover its markers, the dialect exclusions and
the named limits. The [submission plan](docs/08-submission-plan.md) includes
the actual form fields, a short description and a [public demo](https://github.com/Junaid2-7777/sisyphus-redos/releases/tag/validation-preview).
The video shows `f19fbcc`. The later interface code at `7154aae` passed
[all 18 jobs](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50608198026).
Registration was confirmed. Project submission and entrant review remain open.

`scan`, host confirmation and the sourced incident corpus are built.
Performance evidence: `corpus/incidents.json` (22 sourced, 16 found vulnerable, 6
rejected by name), `corpus/safe.json` (62, all `LINEAR`, each checked by the
linear-bound test) and the textbook corpus. The format examples check matching
semantics only.

The owner explicitly requested Tier 2 on 20 December while the earlier
milestones were still partial. The terminal, browser and mutation work is
complete for the validation build. The four dialect exclusions remain
in force. The browser can compare those rejections with the local Python
compiler, without matching a subject. See the [milestone table](docs/README.md#status)
for the remaining work. Version 0.1.0 is on PyPI as
`sisyphus-redos` (docs/02 section 12, Q9); a `v*` tag publishes the next one. The project
page is https://sisyphus-redos.vercel.app; its source is not in this repository.

The owner approved T11 on 19 Dec. With no arguments the prompt opens, covered
by the new prompt tests. Output reads `__version__` (T12). The default for
`--fail-on` is `polynomial` (T3).

## 6. How this owner works

- Commits: authored `Junaid2-7777` (check `git config --local --get user.name`). No
  co-author trailer, no "generated with" line, no tool attribution of any kind, even if
  your own tooling asks for one. One-line messages saying what changed and why.
- History is part of the submission: no squash, amend of pushed commits, force-push or
  rebase.
- Commit on `main` in small steps, each with the full suite green. **Pushing to
  `origin main` needs the owner's explicit yes each time**; never force-push. Check CI
  on all 18 cells after every push, and fix a red cell before anything else.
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

- **S1 and M8.** Review the project and submit the form. The organiser's
  registration acknowledgment does not confirm a project submission.
- **Q5:** time to read the modules, above all `automaton.py`, `ambiguity.py` and
  `budget.py`. Rule R7 says the owner must be able to explain every part;
  docs/08 section 6 lists the questions to practise.
- **Q10:** answered: the owner made the logo with ascii-magic.com. Still to record: the
  source picture, if it was converted from one.

The Q11 and Q12 defaults stand. The existing boundary assertions stay and
no large modules were split.

## 8. Keeping the docs true

The docs were audited against the code at the end of M3 (42 corrections, each checked
by a second reviewer). Keep them that way: when code and a doc disagree, fix one of them
in the same commit and say why (AGENTS.md). Update docs/README.md Status, the docs/09
review table and docs/12 as things are decided, and update this file when what it says
stops being true.
