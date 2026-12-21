# Submission plan

## 1. The submission form

The [official form](https://tally.so/r/YjOzrd) was checked on 20 December 2026.
The [brief](https://codeolympics.com/winter-2026/brief/) sets the deadline at
18:00 UTC on Monday 21 December. The registration receipt is separate from
the project submission. No project submission was sent in this session.

| Field | Entry for the final submission |
|---|---|
| Team name | Use the team name from registration. Keep it unchanged on resubmission. |
| Project name | Sisyphus |
| Contact email | Enter the registered address privately. Reuse it for resubmissions. |
| Team members | Junaid Ahamed, solo. Check the certificate spelling before sending. |
| Discipline | Precision |
| What it does | Use the two sentences in section 2 |
| Public repository | https://github.com/Junaid2-7777/sisyphus-redos |
| One way to see it | The README's "Find a slow pattern" example (`python -m sisyphus check "(a+)+$"`). The [earlier demo (MP4)](https://github.com/Junaid2-7777/sisyphus-redos/releases/download/validation-preview/sisyphus-demo.mp4) shows the validation preview only; replace it if a new one is recorded. |
| Test command | `python -m unittest` |
| Sprint count | Applies to Sprint entries only |
| Optional judge notes | Run from the repository root with Python 3.9 or later. Try `python -m sisyphus check "(a+)+$"` (exponential, with the attack string), `check "\s+$"` (quadratic), `check "^\w+@\w+\.com$"` (linear), `scan PATH`, `check ... --confirm` and `explain "(ab)"`. The README links the incident and safe corpora, the claims ledger and the limitations. |

The entrant must confirm registration, work within the contest window,
a public repository without credentials and with the required README, and
having read the rules. Review the [AI log](11-ai-usage-log.md) and section 6
first. Record the accepted revision and receipt after sending. The latest
submission with the same team name and contact email is the one judged.

## 2. Short description

> Sisyphus decides whether a Python regular expression can be forced into
> catastrophic backtracking: LINEAR only with a proof, EXPONENTIAL or POLYNOMIAL
> only with a measured attack string, and UNPROVEN otherwise, never a guess.
> Its standard-library test suite checks it against CPython, 22 real ReDoS
> incidents (none called linear) and 62 patterns that must be proved linear.

## 3. What the judge can reproduce

The [original full-product plan](https://github.com/Junaid2-7777/sisyphus-redos/blob/f19fbcc62f0b370551584a5fb2cb18d51097166d/docs/08-submission-plan.md)
includes a longer feature list and a proposed video script. These instructions
cover the validation build available today.

- Follow the [README](../README.md) from a clean clone. The two listings
  came from a Windows clone of [the preview](https://github.com/Junaid2-7777/sisyphus-redos/commit/f19fbcc62f0b370551584a5fb2cb18d51097166d).
- Each numbered claim links to collected tests through the [ledger](CLAIMS.md).
  Internal entries distinguish diagnostics and constants from complete features.
- Run `python -m tools.evidence --deep` to repeat the
  [recorded validation work](evidence/validation.json). See the
  [CI matrix](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50608198026)
  for the commands on each operating system.
- Compare the [original mutation run](evidence/mutations-initial.json) with
  the [repeat run](evidence/mutations.json). The sample covers eight edits
  to the interface, input handling and listing code.
- The CLI does not perform backtracking assessments, reproduce slow matches or
  scan source trees. The incident corpus and performance statistics are absent.

## 4. Demo video

This recording covers the earlier CLI preview at `f19fbcc`. It predates
the terminal banner, local playground and mutation checks. Its test count
belongs to that checkout. The current count is in the [run record](evidence/validation.json).

[Download the demo](https://github.com/Junaid2-7777/sisyphus-redos/releases/download/validation-preview/sisyphus-demo.mp4) or open the
[GitHub prerelease](https://github.com/Junaid2-7777/sisyphus-redos/releases/tag/validation-preview). This is a captioned
terminal replay. The commands, output, exit statuses and elapsed times were
captured in a fresh checkout. The display wraps the JSON line and shows
test progress with a counter. The full test command runs at recorded speed.

| Start | Segment |
|---|---|
| 0:00 | A caret identifies a syntax error |
| 0:08 | A group becomes a tree and five instructions |
| 0:21 | A JSON rejection preserves the input |
| 0:31 | Accepted syntax leaves performance unevaluated |
| 0:42 | A bounded read rejects a five-megabyte input |
| 0:51 | All tests run from a fresh checkout |

## 5. AI disclosure

The [README](../README.md#ai-use) summarizes the contributions recorded in
the [session log](11-ai-usage-log.md). The entrant's review remains open.
Do not mark rule R7 complete until the entrant can explain the implementation.

## 6. Being able to explain every part

For each module, before it is counted as done, the person submitting should be able to
answer without looking:

| Module | Questions |
|---|---|
| `charset` | Why intervals and not sets of characters? What does the normal form guarantee? |
| `parser` | How is a literal `{` told from a quantifier? Why is there no recursion? |
| `program` | What do `LOOP_INIT`, `LOOP_CHECK` and `LOOP_ITER` each do? What is the empty-iteration rule and where is it enforced? How does the analysis program differ from the exact one: when is a counted repeat written out, when is it widened, and why is widening safe? |
| `matcher` | What is the trail for? What counts as a step? |
| `automaton` | What is a state? Why do some instructions get two copies? Why are dead ends kept? |
| `ambiguity` | What are EDA and IDA, in one sentence each? Why does "no IDA" mean linear? |
| `budget` | What does one unit count for each work limit? Why does hitting a limit end `UNPROVEN` and never `LINEAR`? |
| `witness` | Why does an attack need a suffix? What happens when no failing suffix exists? |
| `measure` | Why steps and not seconds? What are the thresholds and where do they come from? |
| `verdict` | When is the answer `UNPROVEN`, and why is that not folded into `LINEAR`? |
| `pattern_input` | Why read at most four bytes per character, one CRLF and one extra byte? |
| `cli` and `report` | How do an invalid UTF-8 stream, a syntax error and an accepted pattern differ on stdout, stderr and exit status? |
| `explain` | Why is a character offset different from the column of a displayed escape? How does the listing avoid printing an entire Unicode table? |
| `tools.evidence` | What does the deep count include? Why does a skipped test suppress the report? |
| `tui` | Which dimensions select each banner? How does Ctrl-C restore the previous screen? |
| `playground` | How do UTF-16 offsets map to Python characters? Why can the host accept a feature that the dialect rejects? |
| `tools.mutate` | What makes a detection valid, and why did the first run miss the four-interval case? |

[04-theory.md](04-theory.md) is written as the study guide for these.

## 7. Repository hygiene before the final submission

The repository has been public from the start (open question Q3), so every item applies
to everything already pushed.

- [x] "About" description and topics set: `regex`, `redos`, `security`, `static-analysis`, `python`
- [x] Default branch is `main` and is green
- [x] No stray branches with half-finished work that a judge might open
- [x] Issues enabled, so a judge can report something
- [x] `LICENSE` present (MIT, already in the repository)
- [x] `.gitignore` covers caches, virtual environments, editor folders, recordings
- [x] Checked the current tree for home paths, email addresses and common
      key formats. An earlier contest brief included the organiser's public
      address. The brief now links to the event page. History was preserved.
- [x] The recording is hosted as a release asset outside the Git tree.

## 8. After submission

- Keep the repository public until at least 8 January 2027.
- Do not push to `main` after the deadline in a way that changes what a fresh clone
  does. Judges score the code as it was at the deadline, but they clone what is there.
  If fixes are wanted later, put them on a separate branch.
- Watch the repository's issues and the Discord during the judging period, 22 December
  to 6 January, in case a judge asks a question.
- Results are announced on Discord on 8 January 2027.
