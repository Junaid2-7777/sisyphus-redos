# Submission plan

What the judges will see, in the order they will see it: the form, the README, the
video, then the code and tests.

## 1. The submission form

One person submits for the team at https://tally.so/r/YjOzrd. It can be resubmitted
until the deadline, and the latest one counts.

Have ready:

| Field we expect | Value |
|---|---|
| Discipline | Precision |
| Project name | Sisyphus |
| Repository URL | The public GitHub URL of `sisyphus-redos` |
| One way to see it | The demo video URL. Add the live playground URL if tier 2 produced one |
| Team | Every member's name and the email they registered with |
| Short description | The paragraph in section 2 |

The exact fields are not known until the form is opened. Open it early, at the first
submission milestone, so nothing on it is a surprise at the end.

## 2. Short description

For the form and the repository's "About" field.

> Sisyphus proves whether a Python regex can be forced into catastrophic backtracking.
> A "safe" verdict is a proof. A "vulnerable" verdict comes with the attack string and
> the measured blow-up. Anything it cannot decide, it says so. Standard library only,
> one command to run, one command to test.

## 3. README outline

The README is the first thing every judge reads and the thing they run the project
from. It must work for a judge who gives it two minutes and for one who gives it an
hour. Target length: what fits comfortably in a five-minute read, with detail linked
out to `docs/`.

1. **Title and one line.** "Sisyphus: find the boulder your regex can never finish
   pushing."
2. **Status line.** Discipline: Precision. Code Olympics Winter Championship 2026. CI
   badge. Python 3.9 and later. No dependencies.
3. **Thirty seconds.** Three commands and their real output:
   ```
   git clone <url> && cd sisyphus-redos
   python -m sisyphus check "(a+)+$"
   python -m unittest
   ```
   On Windows, the same commands work in PowerShell. Say so.
4. **What it does**, in four sentences, with one vulnerable and one safe example.
5. **What a verdict means.** The outcome table from the product spec. This is where the
   precision of the claims is established: proof, measurement, or unproven.
6. **Try to break it.** An invitation with the interactive prompt, and a short list of
   inputs to try in each of the four hostile categories. Each item carries a claims
   marker.
7. **How it is tested.** The oracles, in a small table: what is checked, against what,
   how many cases. The numbers come from `tools/evidence.py`.
8. **Edge cases covered.** The named list the brief asks for, grouped as empty,
   malformed, huge, ambiguous. Each with its claims marker.
9. **Limits.** Everything not handled, stated plainly, each with a marker to the test
   that proves the clean rejection. Includes the `UNPROVEN` rate on the corpus.
10. **Real incidents.** The sourced corpus table: incident, pattern, verdict, link.
11. **How it works.** One diagram and five sentences, linking to the theory and
    architecture docs.
12. **Decisions.** Required by the rules. The six decisions from the architecture file,
    one or two sentences each.
13. **How AI tools were used.** Required by the rules. Section 5 below.
14. **Repository map.** Where things are.
15. **Licence.**

Rules for writing it:

- Every factual claim about behaviour carries a marker like `[C-12]` that the ledger
  test checks. No marker, no claim.
- Every number is produced by a script, from a real run.
- Every command shown has been run on a fresh clone, and its output pasted, not typed.
- No adjectives doing the work of evidence. "Tested against CPython on N patterns",
  with N, in place of "thoroughly tested".
- The limits section is not hidden at the bottom of a collapsed block.
- Plain ASCII in terminal examples so they render the same everywhere.

## 4. Demo video

Three minutes, screen recording with voice or captions. Uploaded unlisted to a video
host, linked at the top of the README and on the form.

| Time | Shot | Point being made |
|---|---|---|
| 0:00 to 0:20 | A Python prompt. `re.search` with `(a+)+$` on 30 characters. It hangs. Ctrl-C | The problem is real and it is one line |
| 0:20 to 0:50 | `python -m sisyphus check "(a+)+$"`. The boulder and the hill appear | It finds the attack and measures it |
| 0:50 to 1:10 | The same check with `--confirm`. Real seconds, then a timeout | The measurement matches the machine |
| 1:10 to 1:35 | `(a+b)+$` and `(a+)+` unanchored. Both look dangerous. Neither is reported as vulnerable | No false alarms from shape alone |
| 1:35 to 2:00 | A sourced incident pattern. Verdict and attack string | It works on real failures |
| 2:00 to 2:25 | Hostile input: a syntax error with caret, a backreference rejected by name, a 5 MB pattern rejected instantly | Wrong input fails loudly and clearly |
| 2:25 to 2:50 | `python -m unittest`. The count and `OK`. A glance at the claims ledger and the CI matrix | Every claim has a test, on 18 configurations |
| 2:50 to 3:00 | The README's limits section | Honest about what it does not do |

Record at a large font size. Do not speed up terminal output. If something takes four
seconds, show the four seconds.

A fallback for the first submission: a 45-second unedited capture of the two core
commands. Replace it with the full video before the final submission.

## 5. AI disclosure text

Drafted here so it is honest from the start and updated from
[11-ai-usage-log.md](11-ai-usage-log.md) at the end. To be rewritten to match what
actually happened.

Points it must cover:

- Which tools were used.
- What they were used for: research on the contest and past results, idea generation
  and selection, naming, the planning documents in `docs/`, and whatever share of code
  and tests they end up writing.
- How the output was checked: every expected test value comes from CPython or from a
  separate reference matcher, not from the tool that wrote the code under test.
- What the human did: the decisions, the review of every module, and the verification
  of sources for the incident corpus.
- A statement that the team can explain every part of the code, which is the rule.

Rule R7 makes the last point a condition of entry. Section 6 is how it is made true.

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

[04-theory.md](04-theory.md) is written as the study guide for these.

## 7. Repository hygiene before the final submission

The repository has been public from the start (open question Q3), so every item applies
to everything already pushed.

- [ ] "About" description and topics set: `regex`, `redos`, `security`, `static-analysis`, `python`
- [ ] Default branch is `main` and is green
- [ ] No stray branches with half-finished work that a judge might open
- [ ] Issues enabled, so a judge can report something
- [ ] `LICENSE` present (MIT, already in the repository)
- [ ] `.gitignore` covers caches, virtual environments, editor folders, recordings
- [ ] No file contains a home directory path, a user name from a local machine, or an
      email address beyond what git itself records
- [ ] Large binary files are not committed. The video is linked, not stored

## 8. After submission

- Keep the repository public until at least 8 January 2027.
- Do not push to `main` after the deadline in a way that changes what a fresh clone
  does. Judges score the code as it was at the deadline, but they clone what is there.
  If fixes are wanted later, put them on a separate branch.
- Watch the repository's issues and the Discord during the judging period, 22 December
  to 6 January, in case a judge asks a question.
- Results are announced on Discord on 8 January 2027.
