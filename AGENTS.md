# AGENTS.md

Instructions for AI coding agents working in this repository. Humans are welcome to read
it too.

## What this is

Sisyphus is a command-line tool that decides whether a Python regular expression can be
forced into catastrophic backtracking (ReDoS). It is an entry in the **Precision** lane
of Code Olympics Winter Championship 2026: "ship your own test suite". Judges run the
tests, read them, then try to break the program with their own input.

Deadline: Monday 21 December 2026, 18:00 UTC. Check
[docs/07-build-schedule.md](docs/07-build-schedule.md) for the current milestone and its
cut lines before starting work.

## Read before changing anything

| Need | File |
|---|---|
| Contest rules and scoring | [docs/01-contest-brief.md](docs/01-contest-brief.md) |
| What the tool must do | [docs/02-product-spec.md](docs/02-product-spec.md) |
| Supported regex syntax and error messages | [docs/03-regex-dialect.md](docs/03-regex-dialect.md) |
| Why the analysis is correct | [docs/04-theory.md](docs/04-theory.md) |
| Modules, data structures, algorithms | [docs/05-architecture.md](docs/05-architecture.md) |
| What to test and how | [docs/06-test-plan.md](docs/06-test-plan.md) |
| Unsettled decisions and facts awaiting verification | [docs/12-open-questions.md](docs/12-open-questions.md) |
| Where the build stands, what is next, traps in the code | [handoff.md](handoff.md) |

The docs are the specification. If code and docs disagree, stop and resolve it: fix the
code, or change the doc in the same commit and say why.

## Commands

```
python -m sisyphus check PATTERN     # run the tool
python -m unittest                   # run every test
python -m unittest -v tests.test_parser_rejects   # run one module
```

Both must work from a fresh clone with nothing installed.

## Hard rules

1. **Commits.** Every commit is authored by the identity in this repository's local git
   configuration (`Junaid2-7777`). Verify with `git config --local --get user.name`
   before committing. Never add a co-author trailer, a "generated with" line, or any
   other tool attribution to a commit message.
2. **History.** No squashing, no amending pushed commits, no force-pushing, no rebasing
   published branches. The commit history is part of the contest submission.
3. **Standard library only.** No third-party imports in `sisyphus/`, `tests/` or
   `tools/`. No install step may ever become necessary.
4. **Python 3.9 floor.** No `match` statements, no `X | Y` unions evaluated at run time,
   nothing newer than 3.9. Put `from __future__ import annotations` at the top of every
   module, except `sisyphus/__main__.py`, which deliberately runs only the Python
   version check before importing the package (see its docstring), and the empty
   `tests/__init__.py`.
5. **New code only.** Do not copy code from other projects or paste in library source.
   Everything in the submission is written inside the contest window.
6. **Never commit `docs/internal/`.** It is git-ignored on purpose. Do not remove the
   ignore rule, do not force-add files from it, and do not quote its contents in tracked
   files.
7. **No secrets or personal paths.** No tokens, keys, home-directory paths or email
   addresses in tracked files.
8. **Scope.** Build what the current milestone lists. Tier 2 features stay untouched
   until everything in tiers 1 and 1b is green.

## Correctness rules

These exist because a wrong answer costs more here than a missing feature.

1. **Tests first.** Write the tests for a behaviour, watch them fail for the right
   reason, then write the code.
2. **Never derive an expected value from the code under test.** Expected values come
   from CPython's `re` module, from the reference matcher's step counts, or from a cited
   source. If an expected value is not obvious, add a comment saying where it came from.
   Do not run the program and paste its output into a test.
3. **No fact from memory.** Regex texts from real incidents, paper citations and
   per-version Python behaviour must be checked against a primary source, with the URL
   recorded. If you cannot verify something, mark it unverified and add it to
   [docs/12-open-questions.md](docs/12-open-questions.md). Do not present it as fact.
4. **Three verdicts, never two.** `LINEAR` only when proven. `EXPONENTIAL` or
   `POLYNOMIAL` only when measured on the reference matcher. Otherwise `UNPROVEN`. Never
   report a vulnerability from the shape of a pattern, and never fold `UNPROVEN` into
   `LINEAR`.
5. **Reject by name.** Any construct outside the supported dialect is rejected with its
   feature name and position. Never silently ignore or approximate one.
6. **Every claim has a test.** A behavioural claim added to the README needs a marker
   and a row in the claims ledger. `tests/test_claims_ledger.py` enforces this.
7. **Every bug becomes a test.** When a differential or fuzz test finds a failure, add
   the triggering input as a named regression test before fixing it.

## Robustness rules

1. **No recursion over input-sized data.** Parser, compiler, tree walks and graph
   algorithms use explicit stacks.
2. **Every loop over input-sized work has a counter and a limit** from
   `sisyphus/limits.py`. Hitting one is a defined outcome, not an exception.
3. **No wall-clock limits in the core.** Behaviour must be identical on a fast and a
   slow machine. Only `confirm.py` uses timeouts.
4. **Deterministic output.** No timestamps, no set-iteration order reaching output, no
   unseeded randomness.
5. **No tracebacks to the user.** Raise a `SisyphusError` subclass. `cli.py` is the only
   module that turns errors into messages and exit codes.
6. **ASCII-safe output by default.** Attack strings are printed escaped. Assume a
   Windows console with a legacy code page.
7. **Cross-platform.** Use `os.path` or `pathlib`. Never invoke a shell. Start child
   processes with an argument list.

## Code style

- One module per pipeline stage, each short enough to read in one sitting.
- Each module opens with a docstring stating the invariant it protects.
- Comments explain why. Delete any comment that restates the code.
- Names say what a thing is: `iteration_start`, not `ls`.
- Type hints on public functions. No run-time type checking.
- No dead code, no commented-out code, no leftover debugging output.
- `matcher.py` must not import `automaton`, `ambiguity`, `witness` or `measure`. Its
  independence from the analysis is what makes it a valid check on the analysis.

## Workflow

1. Check the milestone and the clock in [docs/07-build-schedule.md](docs/07-build-schedule.md).
2. Work in small steps. After each passing step: run `python -m unittest`, then commit
   with a one-line message saying what changed and why, for example
   `parser: reject backreferences by name with position`.
3. `main` must always be something a judge can clone and run. Do not push a red suite to
   it.
4. At the end of a session, add a row to [docs/11-ai-usage-log.md](docs/11-ai-usage-log.md)
   describing what the AI did and how it was checked. Contest rule R7 requires this
   disclosure. Record it accurately, including when the AI wrote most of something.
5. The repository owner must be able to explain every part of the code. Prefer the
   straightforward implementation over the clever one, and say so when a piece of code
   is subtle.

## When unsure

- If the spec is silent, check what CPython's `re` does and follow it.
- If a change would weaken a test, loosen a threshold, or widen what is accepted, stop
  and ask.
- If the schedule's cut line for the current milestone has passed, apply the cut. Do not
  compress the test work to make room for features.
