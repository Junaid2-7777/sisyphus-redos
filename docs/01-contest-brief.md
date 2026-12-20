# Contest brief

Code Olympics Winter Championship 2026, edition 03. Organised by Hackathon Raptors, a UK
community interest company (15557917). Everything here is taken from the event page and
the full brief published on 17 December 2026. Links are in [13-sources.md](13-sources.md).

## 1. Dates

All times UTC. IST is UTC+5:30.

| When (UTC) | When (IST) | What |
|---|---|---|
| 17 Dec | 17 Dec | Full brief published |
| Fri 18 Dec, 18:00 | Fri 18 Dec, 23:30 | Kickoff. Submission form opens |
| Mon 21 Dec, 18:00 | Mon 21 Dec, 23:30 | Submissions close. Late entries are not accepted |
| 22 Dec to 6 Jan | | Judging, asynchronous, at the judges' own pace |
| 8 Jan 2027 | | Winners announced on Discord with score breakdowns |
| By 22 Jan 2027 | | Prize money paid |

## 2. Format

- 72 hours, online, free to enter.
- Teams of 1 to 4. Solo entries are welcome.
- Each team enters **one** lane with **one** project. A project cannot count in two lanes.
- One person can be in only one team.
- Any programming language.
- You name your lane on the submission form, so the lane can still change during the build.

## 3. The four lanes

| Lane | Hard rule | Judged on |
|---|---|---|
| Sprint | 300 lines, standard library only | How much working, useful software fits in the budget |
| **Precision** | Ship your own test suite | Correctness under hostile input, and how well the tests cover the edge cases |
| Endurance | No size limit | Scope delivered end to end, and how well the parts hold together |
| Freestyle | Open topic | Originality of the idea and how far it was taken |

### Precision, in full

The organiser's wording: build something where being right matters, such as a parser, a
calculator, a converter or a scheduler. The repository includes the tests that prove it.
Judges run them and then try to break the program.

How tests are checked:

1. The test suite is in the repository and runs with **one command**. That command is
   written in the README.
2. Judges run the suite **from a clean checkout**, then **read the tests**.
3. Judges then feed the program **inputs of their own: empty, malformed, huge or
   ambiguous**.
4. Name the edge cases you cover. If there is a case you do not handle, say so in the
   README. **A claim with no test behind it counts against you.**

Libraries, frameworks and any test framework are allowed in Precision.

What wins, per the event page:

- Tests run with one command.
- Edge cases named and covered.
- Wrong input fails loudly and clearly.

What loses:

- Tests that only check the happy path.
- Tests written to match whatever the code prints.
- Untested claims in the README.

## 4. Scoring

Every project in every lane is scored on the same four criteria. Each submission is
scored independently by several judges. The final score is the weighted average across
the judges who reviewed it.

| Criterion | Weight | What judges look for |
|---|---|---|
| Functionality | 30% | It works as described, handles bad input without crashing, and runs from the README |
| Discipline Mastery | 30% | For Precision: correctness under hostile input, and how well the tests cover the edge cases |
| Code Quality | 20% | Readable structure, sensible names, clear separation of concerns, comments that explain why and not what |
| Innovation | 20% | An approach the judges did not expect, or a familiar problem solved in a better way |

The overall champion is the single highest score across all four lanes. A lane gold and
the overall title can go to the same team.

## 5. Prizes

| Award | Cash |
|---|---|
| Overall champion | $800 |
| Sprint gold | $300 |
| Precision gold | $300 |
| Endurance gold | $300 |
| Freestyle gold | $300 |

- The champion is also the gold of their own lane, so they take $1,100 in total.
- Gold, silver and bronze in each lane get a digital medal and a certificate.
- Every team that submits gets a certificate of participation.
- Every project gets scores and written comments from several judges.
- Paid by 22 January 2027 after a short identity check (legal name and payment details),
  in USD by bank transfer or in USDT, to people and never to a company. No country is
  excluded. The organiser covers its own transfer fees.

## 6. Rules

| # | Rule | Detail |
|---|---|---|
| R1 | The window | All code in the submission is written between Fri 18 Dec 18:00 UTC and Mon 21 Dec 18:00 UTC. Planning, sketching and picking a stack before kickoff is fine. The commit history should show the build, so commit often |
| R2 | Teams | 1 to 4 people, each one registered. One discipline, one project |
| R3 | Language | Any. Frameworks and libraries are allowed in Precision, Endurance and Freestyle |
| R4 | Sprint line count | Does not apply to us |
| R5 | Precision tests | A test suite in the repository that runs with one command. Judges run it, read it, then feed the program inputs of their own |
| R6 | Repository | A public GitHub repository with a README naming the discipline, how to run the project and the decisions behind it, plus a live link, a build or a short video |
| R7 | AI tools | Allowed. Someone on the team must be able to explain every part of the code, and the README says how the tools were used |
| R8 | Deadline | Submissions after Mon 21 Dec 18:00 UTC are not accepted. The latest submission is the one judged |
| R9 | Ownership | You keep all rights to your code |

Further points from the brief's questions and answers:

- A project started before kickoff cannot be used. Ideas, notes and skills carry over.
- A framework's own starter files are fine outside Sprint if generated after kickoff.
- No licence is required. The repository only has to be public.
- Deployment is not required. Judges run the project from the README, "so spend your
  time there first".
- Judges will not pay for API keys. A project that needs a paid service must offer a free
  tier, a test mode or recorded data. Sisyphus needs no network and no keys.
- You can register after kickoff, until the submission deadline. Register before you
  submit.
- Under-18s can enter and win with a parent or guardian's consent by email.
- Judges score the code **as it was at the deadline**. Later commits do not count.

## 7. What to submit

1. A **public GitHub repository**, kept public at least until 8 January 2027.
2. A **README** with: the discipline, how to run the project, the main decisions behind
   it, and how AI tools were used.
3. **One way to see it**: a live link, a build or a short video.
4. **The team.** Have every member's registration details ready. The live
   [form](https://tally.so/r/YjOzrd) checked on 20 December asks for one
   contact email and member names. See the [field list](08-submission-plan.md).

You can submit again before the deadline. The latest submission is judged.

### The organiser's pre-submission checklist

- [x] Every team member filled in the registration form
- [x] The repository is public, and opens in a private browser window
- [x] The README names the discipline and the commands to run the project
- [x] A fresh clone works with those commands
- [x] Precision: one command runs all the tests
- [ ] No passwords, keys or tokens are in the repository

## 8. Links

| What | Where |
|---|---|
| Event page | https://codeolympics.com/winter-2026/ |
| Full brief | https://codeolympics.com/winter-2026/brief/ |
| Registration form (every person) | https://tally.so/r/5Xb5RQ |
| Submission form (one per team) | https://tally.so/r/YjOzrd |
| Discord | https://discord.com/invite/xfYPDZYqeh |
| Private questions | Use the contact details on the [event site](https://codeolympics.com/winter-2026/) |

## 9. How each rule shapes Sisyphus

| Rule or criterion | Consequence for the build |
|---|---|
| "Runs from the README" is inside the 30% Functionality score | No install step. `python -m sisyphus` works from a fresh clone on Windows, macOS and Linux, Python 3.9 and later |
| Judges feed "empty, malformed, huge or ambiguous" input | Every one of those four words gets a named test group. See [06-test-plan.md](06-test-plan.md) section 5 |
| "Wrong input fails loudly and clearly" | Every error names the problem, the position and the offending text, and sets a non-zero exit code. See [03-regex-dialect.md](03-regex-dialect.md) section 5 |
| "A claim with no test behind it counts against you" | A claims ledger maps every README claim to test names, and a test fails the build when a claim has no test. See [06-test-plan.md](06-test-plan.md) section 8 |
| "Tests written to match whatever the code prints" loses | Expected results come from sources outside our code: CPython's own `re` module, and step counts measured by a separate reference matcher |
| "If there is a case you do not handle, say so" | A "Limits" section in the README lists every unsupported construct, each backed by a test proving it is rejected cleanly |
| R1, commit history shows the build | Commit after every working step. No squashing |
| R7, AI disclosure | [11-ai-usage-log.md](11-ai-usage-log.md) is kept current and summarised in the README |
| Comments that explain why | Module docstrings state the invariant each module protects. No comments restating the code |
