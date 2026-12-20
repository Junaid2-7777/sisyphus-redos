# Risk register

What could go wrong, how likely, how bad, and what is done about it. Likelihood and
impact are judgements on a scale of low, medium, high. Reviewed at every milestone.

## 1. Correctness risks

| # | Risk | Likelihood | Impact | Prevention | If it happens |
|---|---|---|---|---|---|
| C1 | The automaton does not contain exactly the matcher's paths, so `LINEAR` is unsound | Medium | High | Path-count agreement test (test plan 4.4) on random patterns. Linear-bound test on every `LINEAR` verdict | Each disagreement is a bug to fix before any other work. If a class of pattern cannot be made to agree, that construct becomes unsupported |
| C2 | The empty-iteration rule is modelled wrongly | Medium | High | Differential test on match results and group values against `re`. Timing experiments that separate the candidate rules. Read the CPython engine source for the loop operators during M2 | Adjust `LOOP_ITER`. It is the single place the rule lives |
| C3 | The IDA or EDA search has a bug | Medium | High | Hand-built automata with known class. Brute-force path counting cross-check on small cases | Fix. The cross-check localises it |
| C4 | A judge supplies a pattern we call `LINEAR` that CPython is slow on | Low | High | C1 to C3. `search` mode default, which is the pessimistic one. The retry state is part of the model | Treat as the highest priority bug. Reproduce with the reference matcher. If CPython is slow for a reason outside backtracking paths, document it as a limit |
| C5 | A judge supplies a pattern we call vulnerable that is not | Very low | High | Positive verdicts require measured growth on the reference matcher. There is no path to a positive verdict from structure alone | Would mean the matcher disagrees with `re`. Covered by the differential test |
| C6 | Too many patterns come out `UNPROVEN`, and the tool looks evasive | Medium | Medium | Fallback suffixes. The refinement for immediately-accepting regions. Publish the rate | Explain it in the README with the unanchored `(a+)+` example. An honest `UNPROVEN` is still a correct answer |
| C7 | Reported polynomial degree is wrong | Medium | Low | Degree reported is the measured one. Predicted versus measured compared across the corpus | Report "polynomial, measured exponent k" without the theoretical degree |
| C8 | Measurement thresholds misclassify a borderline case | Low | Medium | Structural EDA is required for an exponential verdict. Threshold tests with just-inside and just-outside series | Tune thresholds against the corpus. Record the reasoning |
| C9 | Our parser disagrees with `re.compile` on an obscure construct | High during the build, low at the end | Medium | Differential test with fuzzing and truncations of every corpus pattern | Each disagreement becomes a regression test |
| C10 | CPython versions differ in a way the version table misses | Medium | Medium | CI on six versions from M0 | Add the row. The test output names the construct |
| C11 | Unicode class tables differ from `re` | Low | Medium | Full code point comparison test | Fix the predicate used |

## 2. Robustness risks

| # | Risk | Likelihood | Impact | Prevention | If it happens |
|---|---|---|---|---|---|
| R1 | A crafted pattern makes the analyser itself blow up. A ReDoS checker with a denial of service bug would be the worst possible finding | Medium | High | Every loop has a counter and a limit. No wall-clock dependence. Hostile "huge" tests with a watchdog. Fuzz property F8 | Find the unbounded loop, add the counter, add the pattern as a test |
| R2 | `RecursionError` on deep nesting | Medium | High | No recursion over input-sized structures anywhere. Nesting-depth limit. Test with 10,000 nested groups | Convert the offending walk to an explicit stack |
| R3 | A traceback reaches the user | Medium | High | Single top-level handler. Fuzz property F9 | Fix the cause. The handler is a net, not a fix |
| R4 | Memory exhaustion in the product searches | Medium | Medium | Budgets on explored nodes (`MAX_PAIR_NODES`, `MAX_TRIPLE_NODES`) and on the work at each node (`MAX_PRODUCT_STEPS`, `MAX_CHARSET_WORK`, with `MAX_CACHED_INTERVALS` capping remembered intersections). The worst input found so far peaks at about 650 MB within every limit (open question T9) | Lower the budgets (T9 option b). Outcome becomes `UNPROVEN: analysis budget` |
| R5 | Windows console cannot print a character and the program dies with an encoding error | Medium | High | ASCII-only output by default. Attack strings printed escaped. Output stream configured to replace unencodable characters | Test on Windows in CI with a legacy code page set |
| R6 | Shell quoting mangles a judge's pattern and the result looks like our bug | High | Medium | Interactive prompt, `--stdin`, `--pattern-file`. README shows these first for anything with special characters | The echoed pattern in the output shows what was received |
| R7 | `--confirm` leaves a runaway child process | Low | Medium | Timeout with kill. Child started without a shell | Test that the child is gone after a timeout |
| R8 | Tests are flaky on a slow CI runner | Medium | Medium | No time assertions in the default suite. Host confirmation tests are opt-in | Move any timing-sensitive test behind the opt-in variable |

## 3. Runnability risks

| # | Risk | Likelihood | Impact | Prevention | If it happens |
|---|---|---|---|---|---|
| U1 | A judge has Python 3.9 or 3.10 and something newer is used | Medium | High | Floor 3.9 enforced by CI from M0 | CI fails on the commit that introduces it |
| U2 | A judge types `python` and gets Python 2 or nothing | Medium | Medium | README gives `python3` and `py -3` alternatives in one line. A version check at start-up prints a clear message on anything below 3.9 | Nothing more can be done from our side |
| U3 | The test suite takes too long and a judge gives up | Medium | Medium | 90-second budget. A progress dot per test is the default `unittest` output | Reduce default fuzz iterations |
| U4 | Works on Windows, fails on macOS or Linux, or the reverse | Medium | High | CI on all three from M0. Path handling through `os.path` only. No shell use | CI shows it within minutes |
| U5 | The repository is still private at submission | Low | Fatal | Final checklist item: open in a private browser window | Make it public |

## 4. Schedule risks

| # | Risk | Likelihood | Impact | Prevention | If it happens |
|---|---|---|---|---|---|
| S1 | The analysis core takes longer than planned | High | High | Cut lines fixed in advance ([07-build-schedule.md](07-build-schedule.md) section 4). First submission at hour 48 | Apply the cut lines. Ship a narrower dialect that is fully correct |
| S2 | Time goes into tier 2 while tier 1 is incomplete | Medium | High | Tier 2 is locked until M6 is green | Stop. Remove the partial work |
| S3 | The README and video are rushed | High | High | They have their own milestone. The README outline and video script already exist | Use the fallback video. Never cut the limits section or the claims markers |
| S4 | Illness, power cut, network outage near the deadline | Low | Fatal | First submission a day early. Final target six hours early. Push after every milestone | The earlier submission stands |
| S5 | A late change breaks the build after the last rehearsal | Medium | High | Feature freeze twelve hours before the deadline. Only fixes after it, each followed by a full suite run and CI | Revert the change |

## 5. Contest risks

| # | Risk | Likelihood | Impact | Prevention | If it happens |
|---|---|---|---|---|---|
| K1 | Not registered, or a team member not registered | Low | Fatal | First item on the M0 checklist | Register. It stays open until the deadline |
| K2 | Code judged as written outside the window | Low | Fatal | Nothing was written before kickoff. Commit history starts after it. Planning docs are dated | Point to the history |
| K3 | Unable to explain part of the code when asked | Medium | High | Section 6 of the submission plan. Review every module before it counts as done | Do the review late rather than never |
| K4 | A README claim has no test | Medium | High | Claims ledger test | The suite is red until fixed |
| K5 | An incident pattern is misattributed | Medium | Medium | Corpus rules: primary source URL required, copied exactly, date checked | Remove the entry |
| K6 | A citation in the theory file is wrong | Medium | Low | Check each against the primary source before it appears in the README | Correct or remove |
| K7 | Another team submits a similar tool | Low | Medium | None needed. The differentiator is the proof and measurement discipline, not the topic | Nothing |
| K8 | A rule clarification on Discord changes something | Low | Medium | Check announcements at the start of each session | Adapt |

## 6. The three risks that matter most

1. **C1 and C2 together.** If the automaton and the matcher disagree, nothing else is
   worth anything. This is why the path-count agreement test is built in M3, before any
   verdict exists.
2. **R1.** The analyser must be the one program in the room that cannot be made slow by
   a regex.
3. **S1.** The core is real computer science on a three-day clock. The defence is a
   narrow dialect done completely, with everything outside it rejected by name.

## 7. Review after M3 (19 December 2026)

| # | What happened |
|---|---|
| C1 | Prevention in place: `tests/test_automaton_vs_matcher.py` checks path counts against the matcher (about 4.7 million random cases in review). The linear-bound test comes with verdicts in M4 |
| C2 | Mitigated: the engine source was read and V1 and V2 verified. The matcher differential agrees with `re` apart from two documented version rows |
| C3, C7 | Happened: the IDA chain undercounted the degree (`a*a*b*b*` gave 1, not 2). Fixed in `6e6502e` with regression tests. `tests/test_ambiguity.py` checks against an independent oracle |
| C9 | Happened in M1: review found four crash or slow-path bugs in the parser, fixed with regression tests (`342b0d0`, `becff65`) |
| C10 | Happened: version-table boundaries inferred from 3.10, 3.12 and 3.14 were wrong on 3.9, 3.11 and 3.13. CI caught them, fixed in `7c47c52` and `8310811` |
| R1 | Happened in M3: inputs within every limit took minutes and gigabytes. Every loop of the analysis is now charged to a limit (`d35e484`, `c76cd32`, `1704ac1`). The worst found still takes 5.5 to 6.7 s per mode and about 650 MB (T9) |
| S1 | Not happened: M2 and M3 finished ahead of their targets |

## 8. M5 input review (19 December 2026)

| # | What happened |
|---|---|
| R1, R2 | A bounded read rejects a large stream before parsing. Tests check the byte count independently of the file size. Group depth has a separate test within the length limit. |
| R3 | A closed or absent stdin used to reach the internal error path during M5. It now reports an input error. A child process test closes the reader before starting the command and checks stderr through shutdown. |
| R5 | The text and JSON tests compare bytes under strict ASCII output and three hash seeds. Only terminal verdict labels can use colour. |
| R6 | Tests supply the same malformed pattern through all three sources and compare the original text, rejection position, JSON and status. A repeated flags option could hide an earlier error and now fails validation. |

## 9. Validation preview review (20 December 2026)

| Risk | What was verified |
|---|---|
| U1, U4 | All 18 [preview jobs](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50600079270) passed. Each log reports 1,315 tests. The [release tag jobs](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50600713185) also passed. |
| U3 | The preview jobs ranged from 34.736 s to 76.812 s for the suite. Local Windows results varied. The public clone in the recording took 116.538 s. A later fresh local clone of `4d757ec` took 63.613 s for the suite before its additional syntax comparisons. The 90-second target is still a risk. No test counts or budgets were reduced. |
| U5 | The public repository, release page, CI badge and MP4 responded without credentials. The downloaded MP4 matched the local file byte for byte. |
| S2 | The CLI remains limited to validation and syntax explanations. The performance and incident milestones remain open. Tier 2 has not started. |

A check of reachable file versions and commit messages for common key formats,
home paths and email addresses flagged the organiser's public address in an
earlier contest brief. The current brief links to the event site. No history
was rewritten. These automated checks cannot certify the absence of secrets.

## 10. Interface review (20 December 2026)

| Risk | What was checked |
|---|---|
| U1, U4 | All [18 jobs at `7154aae`](https://github.com/Junaid2-7777/sisyphus-redos/actions/runs/50608198026) passed 1,340 tests each. A clean Windows clone exercised the new commands, including a request to the local playground. |
| U3 | Test times in those jobs ranged from 33.815 s to 123.052 s. The three macOS jobs on Python 3.9 to 3.11 exceeded 90 seconds. The clean Windows suite took 129.795 s before extended syntax checks. Runtime remains an open risk. |
| S2 | The owner requested Tier 2 before all earlier milestones were green. The added interfaces use validation only. The local compiler note never changes an unsupported result. |

A desktop check found the editor decoration overlapping long text. It is now
hidden for long or non-ASCII input. The browser also stopped counting before
checking whether extra characters remained. The fix compares consumed UTF-16
units with the full input. The editor was verified at 9,999, 10,000 and
10,001 non-BMP characters. The mutation report covers eight presentation and
input changes only. Both the original survivor and the rerun are recorded.
