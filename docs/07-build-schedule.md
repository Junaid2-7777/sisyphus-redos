# Build schedule

The window is 72 hours. Planning ended at about hour 5. This file fixes what gets built
in what order, what "done" means at each stage, and what is dropped if a stage runs late.

## 1. Clock

IST is UTC+5:30.

| Event | UTC | IST |
|---|---|---|
| Kickoff | Fri 18 Dec 18:00 | Fri 18 Dec 23:30 |
| Planning complete | Fri 18 Dec 23:00 | Sat 19 Dec 04:30 |
| **Feature freeze** | Mon 21 Dec 06:00 | Mon 21 Dec 11:30 |
| **Final submission target** | Mon 21 Dec 12:00 | Mon 21 Dec 17:30 |
| Hard deadline | Mon 21 Dec 18:00 | Mon 21 Dec 23:30 |

The six hours between the target and the deadline are a reserve for things going wrong.
They are not working time.

## 2. Milestones

Each milestone ends with the suite green, a commit, and a push. A milestone is not done
until its exit test passes.

| # | Milestone | Finish by (UTC) | Finish by (IST) | Exit test |
|---|---|---|---|---|
| M0 | Planning, registration, repository skeleton, CI running an empty suite | Sat 19 Dec 02:00 | Sat 19 Dec 07:30 | CI is green on all 18 cells with one trivial test |
| M1 | `limits`, `errors`, `charset`, `syntax`, `parser` with accept, reject and differential tests | Sat 19 Dec 12:00 | Sat 19 Dec 17:30 | Differential syntax test passes on the textbook corpus and 20,000 fuzzed patterns |
| M2 | `program`, `matcher` with semantics and differential tests | Sat 19 Dec 20:00 | Sun 20 Dec 01:30 | Matcher agrees with `re` on corpus and fuzz, all three modes. Every measured case in the experiments file reproduces in step counts |
| M3 | `automaton`, `ambiguity`, path-count agreement test | Sun 20 Dec 06:00 | Sun 20 Dec 11:30 | Path counts agree with the matcher. Hand-built automata classify correctly |
| M4 | `witness`, `measure`, `verdict`. Textbook corpus passes | Sun 20 Dec 12:00 | Sun 20 Dec 17:30 | Every row of the textbook table gives its expected outcome |
| M5 | `cli`, `report`, JSON, prompt, exit codes, hostile-input tests, limits tests | Sun 20 Dec 17:00 | Sun 20 Dec 22:30 | A fresh clone on a second machine or a clean directory runs `check` and the suite from the README draft |
| **S1** | **First submission** | Sun 20 Dec 18:00 | Sun 20 Dec 23:30 | Form submitted with a working repository, a minimal README and a short screen capture. Everything after this improves an entry that already exists |
| M6 | Tier 1b: `scan`, `--confirm`, `explain`, `\b`. Incident corpus sourced. Claims ledger | Mon 21 Dec 00:00 | Mon 21 Dec 05:30 | Ledger test green. At least 15 sourced incidents |
| M7 | README, evidence numbers, demo video, deep fuzz run, tier 2 only if all above is green | Mon 21 Dec 06:00 | Mon 21 Dec 11:30 | README claims all carry ledger markers. Video uploaded |
| M8 | Freeze. Fresh-clone rehearsal on Windows and through CI on Linux and macOS. Final submission | Mon 21 Dec 12:00 | Mon 21 Dec 17:30 | Section 6 checklist complete. Form resubmitted |

Publishing on PyPI ([product spec section 12](02-product-spec.md)) was planned for after
the final submission. The owner asked for it on 21 December; 0.1.0 was published from the
`release/pypi` branch and then merged into `main`.

Sleep is not scheduled here because it depends on the person. The milestone times assume
about 14 working hours a day. If the real figure is lower, apply the cut lines early
instead of compressing the test work.

## 3. Order of work inside each milestone

Tests first, in this lane more than anywhere. For each module:

1. Write the tests for the behaviour in the spec, including the rejections.
2. Run them and see them fail for the right reason.
3. Write the module until they pass.
4. Add the differential or property test.
5. Fix what it finds. Each finding becomes a named regression test.
6. Read the module top to bottom, as a judge would. Rename what is unclear. Delete what
   is unused.
7. Commit.

The commit history should show tests arriving with or before the code they test.

## 4. Cut lines

Decided now, so that nobody negotiates with a deadline at 3 a.m.

| If this is true | Then |
|---|---|
| M1 is not done by Sat 19 Dec 15:00 UTC | Drop flag `x`, `\N{...}`, octal escapes and `\U` from the supported list. They become "unsupported" rejections with tests |
| M2 is not done by Sun 20 Dec 00:00 UTC | Drop group-span comparison from the differential test. Compare match and overall span only |
| M3 is not done by Sun 20 Dec 09:00 UTC | Drop the degree computation. Report polynomial with the measured exponent only |
| M4 is not done by Sun 20 Dec 15:00 UTC | Drop multi-candidate ranking and the fallback suffixes. One candidate per finding. More patterns become `UNPROVEN`, and the README says so |
| M5 is not done by Sun 20 Dec 20:00 UTC | Drop the interactive prompt. Keep `--stdin` |
| S1 has not happened by Sun 20 Dec 22:00 UTC | Stop feature work. Submit whatever runs |
| M6 is at risk | Drop in this order: `explain`, `\b`, `scan`, `--confirm`. The incident corpus and the claims ledger are not droppable |
| Anything in tier 2 is not finished by the freeze | Remove it completely, including its documentation |

Never cut: the differential tests, the hostile-input tests, the claims ledger, the fresh
clone rehearsal.

## 5. Daily checklist

At the start of each working session:

- [ ] `git pull`, suite green locally
- [ ] Check the Discord announcements channel for rule clarifications
- [ ] Read the current milestone's exit test
- [ ] Compare the clock with section 2 and apply section 4 if needed

At the end of each working session:

- [ ] Suite green, committed, pushed
- [ ] CI green on all cells, or the failure understood and noted
- [ ] [11-ai-usage-log.md](11-ai-usage-log.md) updated
- [ ] One line in section 8 below

## 6. Final checklist before the last submission

- [x] Every team member has filled in the registration form
- [x] Repository is public and opens in a private browser window
- [x] README names the Precision discipline in its first screen
- [x] README has the run command and the one test command
- [x] Fresh clone in an empty directory: run command works, test command is green
- [x] Same on a second operating system, through CI
- [x] README states how AI tools were used
- [x] README states the main decisions
- [x] README lists every unsupported case under "Limits"
- [x] Claims ledger test is green
- [ ] No secrets, tokens or personal paths anywhere in the repository or its history
- [x] `docs/internal/` is not in the repository, unless deliberately published
- [x] Demo MP4 downloaded without cookies or credentials and matched the original file
- [ ] CI badge is green on the commit being submitted
- [ ] Entrant confirmed eligibility and submitted the project using the registered contact address
- [ ] The submitted commit hash written down in section 8
- [ ] Nothing is pushed after submission that could break a fresh clone

## 7. Commit rules

- Every commit is authored by the identity set in this repository's local git
  configuration (`Junaid2-7777`). Check with `git config --local --get user.name` before
  the first commit of a session.
- No co-author trailers and no tool attribution lines in commit messages. AI use is
  disclosed where the contest asks for it: the README and
  [11-ai-usage-log.md](11-ai-usage-log.md).
- Commit after every passing step. Small commits are evidence of the build.
- No squashing, no force-pushing, no rewriting history. The history is part of the
  submission under rule R1.
- Messages say what changed and why in one line: `parser: reject backreferences by name
  with position`.
- Never commit generated bulk (caches, virtual environments, recordings). Add them to
  `.gitignore`.
- From M5 the owner requested direct commits to `main`. Keep every commit green so
  a judge can clone it and run the suite.

## 8. Log

One line per session. Time in UTC.

| When | What happened |
|---|---|
| Fri 18 Dec, 18:00 | Kickoff |
| Fri 18 Dec, 21:00 to 23:00 | Research, idea and lane chosen, name chosen, planning docs written on branch `docs/planning`. CPython 3.14.7 measurements taken |
| Fri 18 Dec, 22:20 onward | M0 and M1 on branch `build/core`: skeleton, CI workflow, errors, limits, charset, parser with accept, reject and differential tests (484 tests, green on 3.10, 3.12, 3.14). CI not yet run: nothing pushed |
| Fri 18 Dec, 23:10 to 23:40 | First CI runs. Fixed the 3.9, 3.11 and 3.13 cells (Linux 3.9 runner, version boundaries measured in CI). All 18 cells green; `main` fast-forwarded to `build/core` |
| Fri 18 Dec 23:45 to Sat 19 Dec 01:30 | M2 done, ahead of its Sat 20:00 target: `program` and `matcher`, 787 tests green on 3.10 to 3.14 locally and on all 18 CI cells. The matcher agrees with `re` in all three modes, apart from two documented version differences. Every measured case in the experiments file reproduces in step counts |
| Sat 19 Dec 01:30 to 10:45 | M3 done, ahead of its Sun 06:00 target: the analysis program (counted repeats written out or widened), automaton `T`, and the ambiguity tests with degree. Path counts in `T` agree with the matcher (F5); hand-built automata classify correctly against an independent oracle. Three reviews found a degree undercount (fixed) and inputs that took minutes within every limit: every loop of the analysis is now counted against a work limit (new limits for product steps, walk steps, transition checks and character set work). Open questions V5 and V6 verified against the papers; new questions T7, T8 and T9. Laptop shut down mid-session; no work lost. 1,032 tests green; CI green on all 18 cells up to `c76cd32`, the last push checked |
| Sat 19 Dec 19:00 to 19:45 | No product code changed. PyPI release after the contest planned as `sisyphus-redos` with a `sisyphus` command (product spec section 12, Q9). Terminal interface added as a tier 2 feature with its banner logo (product spec section 13, T10). Every doc audited against the code: 42 corrections, each checked by a second reviewer; new open questions Q10 to Q12 and T11 to T13. `handoff.md` written: from M4 on, a different AI agent does the work. M4 not started |
| Sat 19 Dec 19:45 to 23:00 | M4 done, ahead of its Sun 12:00 target, built in this session after all (the other agent declined the attack-generation parts; its step budget was kept). `alphabet`, `paths`, `witness`, `measure`, `verdict`; the textbook corpus passes with outcome, degree and reason. The polynomial series moved to `sqrt(2)` steps with slopes over length. An adversarial review found five wrong verdicts and a missed exponential; all fixed with regression tests, including the parser now reproducing CPython's alternation rewrites. T14 decided (b) by the owner: steep exponentials such as `(a|a|a)+$` are confirmed on three or more settled points. 1,227 tests green. From M5 on, work is done directly on `main` by another AI agent with the owner; `handoff.md` updated for it |
| Sat 19 Dec, from 23:16 UTC | M5 in progress on `main`. T11 approved. Built the prompt, bounded UTF-8 input, syntax and size checks, text and JSON rendering, exit-code mapping, hostile-input tests, README draft and initial claims ledger. A fresh Windows clone of `70bfdc7` ran the README commands and all 1,294 tests in 47.173 s for the suite. The 71 interface tests passed locally on Python 3.11 through 3.14. The CLI has no performance assessment or generated inputs. Accepted syntax remains unevaluated (exit 3). M5 is incomplete. |
| Sun 20 Dec, from 07:50 UTC | Validation preview on `main`. Added the claims inventory, `explain` tree and exact program, 60 bounded format examples, evidence command, README and [captioned replay](https://github.com/Junaid2-7777/sisyphus-redos/releases/tag/validation-preview). Each of the [18 preview CI jobs](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50600079270) passed 1,315 tests at `f19fbcc`. A fresh Windows checkout of `4d757ec` reproduced both README listings and the 600,000 validation comparisons with seed 20261219. The public demo downloaded without credentials. Registration confirmed. No project submission was sent. M5 and M6 remain partial and the entrant still needs to review the work. |
| Sun 20 Dec, from 09:14 UTC | The owner requested Tier 2 before the original gate. Shipped the terminal interface, local browser playground and fixed mutation sample. `7154aae` passed 1,340 tests on [all 18 CI configurations](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50608198026). A clean Windows clone ran both new commands and 600,000 validation comparisons. Seven of eight sample edits were detected in the first mutation run and all eight after adding a regression test. [Milestone status](README.md#status) lists the incomplete features. No project submission or personal attestations were sent. |
| Sun 20 Dec, from 10:00 UTC | Claude: `check` and the prompt now run the decision procedure (they had only validated syntax, so every accepted pattern was `UNPROVEN`); the report and JSON show the attack; `--confirm` built per theory section 10. Claims C-21 to C-23. 1,353 tests green |
| Sun 20 Dec, from 10:40 UTC | Claude: `scan` built per spec section 5.3 (ast only, dynamic sites listed, skipped files with reasons, `--exclude`, `--strict`, JSON), new limit `MAX_SCAN_FILES`. Claim C-24, L-22. 1,362 tests green |
| Sun 20 Dec, from 11:00 UTC | Claude: sourced incident corpus, 22 entries from fixing commits and post-mortems (a research agent fetched them; four patches re-fetched to check). None `LINEAR`; 14 vulnerable, 6 rejected, 2 `UNPROVEN` (T15). Claim C-25 |
| Sun 20 Dec, from 11:30 UTC | Claude: T15. Stack Overflow miss fixed with a search-mode blocked-prefix fallback measured only after ordinary candidates find nothing (first attempt inside `candidates` broke its invariants, 111 failures, reverted). urllib3 miss diagnosed (EDA masks IDA findings), left open. Incidents now 15 vulnerable, 6 rejected, 1 `UNPROVEN` |
| Sun 20 Dec, from 12:00 UTC | Claude: `--max-steps N` sets each run's step budget (`StepBudget(per_run)`, `decide(max_steps=)`); `explain` ends with the analysis automaton's state count per mode, or says it is over its limit. Two listing tests now check the listing up to the new lines |
| Sun 20 Dec, from 12:15 UTC | Claude: T15 closed. urllib3 found `POLYNOMIAL` via a masked-IDA fallback (`analyse(ida_only=True)` when no EDA candidate fits). Incidents: 16 vulnerable, 6 rejected, 0 `UNPROVEN` |
| Sun 20 Dec, from 12:30 UTC | Claude: safe corpus (62 patterns, each with the reason it is linear; all proved `LINEAR`) and the section 4.8 linear-bound test, which also must reject a quadratic. Stale 'planned' and 'validation preview' statements removed from the spec, test plan and handoff. Fresh clone of d4268b6: 1,372 tests OK. Claim C-26 |
| Sun 20 Dec, from 12:45 UTC | Claude: verdict fuzz properties F6 to F10 (`tests/test_fuzz.py`); deep run of 300 patterns passed. Test plan checklist updated; the 90-second target is still not met |
| Sun 20 Dec, from 13:00 UTC | Claude: `scan` follows `import re as r` and `from re import ...` aliases (Tier 2), dropping any name the file rebinds. Claim C-27 |
| Mon 21 Dec, from 13:45 UTC | Claude: boundary tests for the two scan limits (every limit now has one); hostile-input rows that need a verdict tested, which fixed two spec gaps (`scan` file count, `measurement budget` for a series stopped before any slope) |
| Mon 21 Dec, from 14:30 UTC | Claude: packaged for PyPI (`pyproject.toml` build backend and `sisyphus` command, `cli.console`, trusted-publishing workflow), published 0.1.0 from the `v0.1.0` tag, merged `release/pypi` into `main`; built the project page on Vercel (outside this repository) |
| Mon 21 Dec, from 15:50 UTC | Claude: colour layout for the terminal (gradient banner on bare `sisyphus`, verdict card with step bars, styled prompt); plain output unchanged. Released 0.1.1 |
| Mon 21 Dec, from 16:15 UTC | Claude: TUI overhaul (shadowed banner, SESSION and TRY THESE panels, framed VERDICT and REFERENCE MATCHER panels, session tally); colour now reaches a Windows console without `TERM`. Released 0.1.2 |
| Mon 21 Dec, from 15:45 UTC | At the owner's request Codex brought the [project site](14-project-site.md) into `site/` on main. Added dedicated pages for the method, benchmarks and documentation. Checked the static routes, responsive layouts and interactions. No Python product or package change. |
| Mon 21 Dec, from 16:24 UTC | Codex updated the public site's transitions, sticky header, scrollbar, illustrated footer and homepage entrance. Added the supplied Greek key motif between sections and checked navigation across desktop and mobile layouts. |
