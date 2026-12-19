# AI usage log

Rule R7: AI tools are allowed. Someone on the team must be able to explain every part of
the code, and the README says how the tools were used.

This log is the raw record the README's disclosure section is written from. It is
updated at the end of every working session. It records what was actually done, not
what looks best.

## Tools

| Tool | Used for |
|---|---|
| Claude Code (Anthropic), desktop app | Planning and M0 to M4, with the separate contribution noted in M4 |
| Codex (OpenAI), desktop app | M5 command line work, tests and documentation |

Add any other tool here the moment it is first used.

## Log

Times in UTC.

| When | What the AI did | What the human did | How the output was checked |
|---|---|---|---|
| Fri 18 Dec, about 21:00 to 21:45 | Read the event page, the full brief, both earlier editions, the organiser's results pages and several past winning repositories. Summarised rules and patterns among past winners. Proposed three project ideas with strengths and risks, and recommended one | Asked for the research. Chose the ReDoS idea | Facts were read from the organiser's own pages. Links are in the sources file |
| Fri 18 Dec, about 21:45 | Proposed names | Chose "Sisyphus" and the repository name | Not applicable |
| Fri 18 Dec, about 21:50 to 22:00 | Wrote and ran throwaway timing commands against CPython 3.14.7 to check that the problem still exists and to learn the empty-iteration behaviour | Asked for thorough planning | Results are measurements. Recorded in the experiments file with method |
| Fri 18 Dec, about 22:00 to 23:00 | Wrote the planning documents in `docs/`: contest brief, product spec, dialect, theory, architecture, test plan, schedule, submission plan, risk register, experiments, this log | Set the commit identity rule. To review the documents | To be reviewed by the human. Statements marked as needing verification are listed in the open questions file |
| Fri 18 Dec to Sat 19 Dec, M0 and M1 session | Wrote the package skeleton, CLI stub, CI matrix, `syntax.py`, `scanner.py` and `parser.py` (Claude Code, main session). Four Claude subagents, working in parallel from written briefs, wrote `limits.py` and `errors.py` with their tests, `charset.py` against tests the main session wrote first, the parser accept/reject tests, and the differential and fuzz harness against `re.compile`. A multi-agent review then attacked the parser through four lenses (escapes and classes; groups, flags and quantifiers; robustness; spec and code quality), with an independent agent re-running every reported failure. It confirmed four crash or slow-path bugs, all fixed with regression tests, and several doc errors | Asked for the build to start, asked for up to four agents, added AGENTS.md with the working rules | Every expected value comes from CPython's `re` on 3.10.22, 3.12.15 and 3.14.7, read by running it. Version differences were measured on those three interpreters and recorded in the dialect doc and the test version table. 484 tests pass on all three. The AI wrote nearly all of the code and tests in this session; the human has not yet reviewed the modules (submission plan section 6) |
| Fri 18 Dec, about 23:10 to 23:40, CI repair | Pushed `build/core` on the human's instruction and read the first CI run: the 3.9, 3.11 and 3.13 cells failed. Diagnosed each from the logs: no 3.9 build for Ubuntu 26.04; 3.9.13 on macOS and Windows has no `int()` digit limit; four version-table boundaries had been inferred wrongly from 3.10, 3.12 and 3.14 only. Moved Linux 3.9 to `ubuntu-24.04`, corrected the boundaries to the measured versions, made the table test report every row, and narrowed the `int()`-limit row to the one construct where `re` and Sisyphus differ. Updated the dialect doc, test plan and open question V7 | Asked for the push. Asked that every commit be kept when the branch is merged to `main` | Every boundary comes from a CI cell's observed `re` behaviour, not from Sisyphus. The no-limit path was also checked locally with `PYTHONINTMAXSTRDIGITS=0` on 3.10, 3.12 and 3.14. Three CI runs; the last passed all 18 cells |
| Fri 18 Dec 23:45 to Sat 19 Dec 01:30, M2 | Wrote the exact program encoding and matcher interface into the architecture doc, then `program.py` and `matcher.py` (main session). Four subagents wrote the M2 test modules from that spec alone, without seeing the implementation: program listings, matcher semantics, the differential against `re`, and the experiments reproduced in step counts. Four more checked each module's expected values independently. A second workflow attacked the result from four sides (faithfulness to `re`, robustness, spec conformance, test strength by mutation). It confirmed one performance bug, two test gaps and five doc errors, all fixed with regression tests. Read CPython's `sre_lib.h` to settle the empty-iteration rule and closed open questions V1 and V2 with source links | Asked to continue to M2. Has not yet reviewed `program.py` or `matcher.py` | Expected match results come from `re` on 3.10.22, 3.11.17, 3.12.15, 3.13.16 and 3.14.7, and from the CI cells. Step counts are hand traces written in the test comments. The review's differential ran over 30 million cases with no disagreement beyond the two documented version rows. 13 deliberate bugs were planted in the matcher and compiler; the final tests catch all of them |
| Sat 19 Dec 01:30 to 10:45, M3 | Wrote the M3 spec into the architecture doc (the analysis program, automaton `T`, ambiguity, the path-count agreement), then `automaton.py`, `ambiguity.py`, `budget.py`, the analysis form of `program.py` and `matcher.count_consumptions` (main session). Subagents wrote the M3 test modules from the spec alone: analysis program listings, hand-checked automata, path counts against the matcher, and ambiguity on hand-built automata with an independent brute-force oracle. Three multi-agent reviews attacked the result, each finding checked by a separate verifier. Confirmed and fixed: a degree undercount (`a*a*b*b*` gave 1, not 2); inputs within every limit that took minutes and gigabytes, fixed by counting every loop of the analysis against a work limit; uncounted comparisons of equal character sets; and doc and test errors. Each fix has a regression test that failed first. A subagent read Weber and Seidl 1991 and Allauzen, Mohri and Rastogi 2008 to verify open questions V5 and V6. Mutation runs planted 54 bugs; all but one are caught, and that one is an equivalent form of Tarjan's algorithm. The laptop shut down mid-session; work resumed from the saved state and the review's cache | Asked to continue, and to pick up after the shutdown. Has not yet reviewed `automaton.py`, `ambiguity.py` or `budget.py` | Path counts: about 4.7 million random cases agree with the matcher, which shares no code with the analysis. Ambiguity: hand-worked cases and an oracle that counts accepting paths by matrix powers. Budget boundary tests use counts worked out by hand from the program listings, written in the test comments. Results on 4,018 generated pattern and mode pairs are identical before and after the work-limit rework. Degree definition and theorem hypotheses read from the papers, with page numbers in the open questions file. Suite green on 3.10, 3.12 and 3.14 locally and on all 18 CI cells. The AI wrote nearly all of the code, tests and doc changes in this session |
| Sat 19 Dec 19:00 to 19:45, docs and handoff | Checked the PyPI name `sisyphus` and alternatives through PyPI's own pages, read PEP 541, and wrote the after-contest release plan (product spec section 12, Q9). Read the Python curses HOWTO, Microsoft's console virtual terminal page and no-color.org, and wrote the tier 2 terminal interface section (product spec section 13, T10). Saved the owner's banner logo to `ascii-art.txt`; the AI did not make it. Ran a multi-agent audit of every doc against the code: three auditors proposed 44 edits and a separate verifier checked each against the code (38 confirmed, 6 corrected); the main session left out two and applied the other 42, and recorded the questions that need a decision. Wrote `handoff.md` for the agent that takes over at M4 | Asked for the PyPI plan and chose `sisyphus-redos`. Made the banner logo with https://www.ascii-magic.com/ and trimmed it twice (Q10). Asked for the terminal interface as tier 2 and for the handoff | PyPI availability and the curses, console and `NO_COLOR` rules quoted from their own pages, with URLs and read dates. Each doc correction cites the code lines it rests on, and the verifier re-read them; the commit hashes and test names cited were checked to exist. No product code or tests changed; suite and CI green. The AI wrote all of the doc changes and `handoff.md` |
| Sat 19 Dec 19:45 to 23:00, M4 | Wrote the M4 spec into the architecture and theory docs (atoms, path bound, witness, measurement series, decision procedure), then `alphabet.py`, `paths.py`, `witness.py`, the measurement series in `measure.py` and `verdict.py` (Claude Code, main session). Another AI agent had written `StepBudget` and its tests and declined the rest; that work was kept as its own commit. Three subagents wrote the M4 test modules and the textbook corpus from the spec alone, without seeing the code, and measured the two loose corpus rows on the reference matcher. A review workflow of three finders and a verifier attacked the result; a subagent made the parser reproduce CPython's alternation rewrites, after fetching CPython's 3.9 and 3.12 parser source; a second workflow repaired 26 test fixtures that had used `a|b` as an alternation and fuzzed the rewrite against CPython | Chose to have M4 built here; asked for everything to be merged to `main` at the end; decided T14 (b) | Tests first, each watched failing for the right reason. Expected values from hand derivations, CPython `re` and its parse tree, or reference-matcher step counts recorded in docs/10, never from the module under test. The review's findings were each reproduced by a separate verifier, then turned into named regression tests. The rewrite was compared with CPython's own parse on over 33,000 generated patterns on 3.10, 3.12 and 3.14 with no divergence; the same fuzzer finds 134 divergences in 1,000 patterns on the old parser. Full suite green; CI on all 18 cells checked after each push. Not run on a local 3.9 interpreter; CI covers 3.9 |
| Sat 19 Dec, from 23:16 UTC, M5 validation | Codex wrote all new code, tests and documentation for this part of M5. It added bounded UTF-8 reading, syntax and size validation, the prompt, ASCII text and JSON rendering, status mapping, a README draft and an initial claims ledger. It left the analysis unchanged. The CLI does not run performance checks or report generated inputs. | Approved T11, replacing the no-argument usage test with prompt tests. Asked for work on main. Human review of these changes is pending. | Started with 1,227 passing tests. New behavior was tested first. Expected values came from the spec, hand counts, CPython's compiler and JSON rules. An extra seeded run covered 150,000 strings. Fixed a test oracle for adjacent UTF-16 surrogates using RFC 8259 section 7. Verified 11 README markers against 31 collected tests. All 71 interface tests passed locally on Python 3.11, 3.12, 3.13 and 3.14. A clean Windows clone of `70bfdc7` ran the README commands and all 1,294 tests on 3.14.7. |

## Standing rules for AI use in this project

1. **The AI does not grade its own work.** Expected values in tests come from CPython's
   `re`, from the separate reference matcher, or from cited sources.
2. **No fact enters the README from an AI's memory.** Incident patterns, paper
   citations and version behaviour are each checked against a primary source, and the
   source is recorded.
3. **Every module is read and understood by a human before it counts as done.** The
   questions in the submission plan, section 6, are the check.
4. **Commits carry the human author's identity only.** AI involvement is disclosed here
   and in the README, which is where the contest asks for it.
5. **This log is not tidied up afterwards.** If the AI wrote most of something, the log
   says so.

## Running summary

To be filled in at the end from the rows above.

| Area | Share written by AI | Share written by human | Notes |
|---|---|---|---|
| Research and idea selection | | | |
| Planning documents | | | |
| Product code | | | |
| Tests | | | |
| Corpus sourcing | | | |
| README | | | |
| Demo video | | | |
