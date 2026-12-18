# Sisyphus planning docs

Everything decided, researched and measured before the first line of product code.
Written 18 December 2026, about four hours after kickoff.

## Sisyphus in one paragraph

Sisyphus is a command-line tool that takes a Python regular expression and answers one
question: can an input force this regex into catastrophic backtracking? When the answer
is yes, it hands over the attack string (the boulder), measures how the cost grows as
the string gets longer (the hill), and can confirm the blow-up on the Python you are
running. When the answer is no, it says so only when it can prove it. When it cannot
decide, it says that too.

It is an entry in the **Precision** lane of Code Olympics Winter Championship 2026.

## Hard facts

| | |
|---|---|
| Contest window | Fri 18 Dec 2026 18:00 UTC to Mon 21 Dec 2026 18:00 UTC |
| Deadline in IST | Mon 21 Dec 2026, 23:30 |
| Our internal final-submit target | Mon 21 Dec 2026 12:00 UTC (17:30 IST) |
| Lane | Precision: "ship your own test suite" |
| Language | Python, standard library only, floor version 3.9 |
| Repository | `sisyphus-redos` on GitHub, must be public until at least 8 Jan 2027 |
| Run command | `python -m sisyphus` from a fresh clone, no install step |
| Test command | `python -m unittest` |

## Reading order

| File | What it holds |
|---|---|
| [01-contest-brief.md](01-contest-brief.md) | Every rule, date, scoring weight and submission requirement |
| [02-product-spec.md](02-product-spec.md) | What Sisyphus does: commands, verdicts, output, exit codes, limits |
| [03-regex-dialect.md](03-regex-dialect.md) | Exactly which regex syntax is supported, rejected, and how errors read |
| [04-theory.md](04-theory.md) | Why the analysis is correct: automata, ambiguity, the proofs we rely on |
| [05-architecture.md](05-architecture.md) | Modules, data structures, algorithms, pseudo-code |
| [06-test-plan.md](06-test-plan.md) | The test suite: oracles, fuzzing, corpus, claims ledger, mutation run |
| [07-build-schedule.md](07-build-schedule.md) | Milestones with clock times, cut lines, daily checklist |
| [08-submission-plan.md](08-submission-plan.md) | Submission checklist, README outline, demo video script |
| [09-risk-register.md](09-risk-register.md) | What can go wrong and what we do about each |
| [10-experiments.md](10-experiments.md) | Measurements already taken on CPython 3.14.7 |
| [11-ai-usage-log.md](11-ai-usage-log.md) | Running record of how AI tools were used (required by rule R7) |
| [12-open-questions.md](12-open-questions.md) | Decisions still waiting on a human |
| [13-sources.md](13-sources.md) | Every source consulted |
| [internal/](internal/) | Contest strategy notes. Git-ignored by default, see below |

## About `docs/internal/`

The files in `docs/internal/` are about winning the contest, not about the software:
research on past winners and the judging panel, how each idea was scored, and why this
lane was chosen. The repository is public and judges read it, so these files are
excluded by `.gitignore` to keep that reading out of the submission. Remove the
`docs/internal/` line from `.gitignore` if you want them committed.

## Status

- [x] Contest researched
- [x] Idea, lane and name chosen
- [x] Core technical assumptions measured on CPython 3.14.7
- [x] Planning docs written
- [ ] Every team member registered on the contest form
- [ ] Product code started
