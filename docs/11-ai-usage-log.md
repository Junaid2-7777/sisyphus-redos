# AI usage log

Rule R7: AI tools are allowed. Someone on the team must be able to explain every part of
the code, and the README says how the tools were used.

This log is the raw record the README's disclosure section is written from. It is
updated at the end of every working session. It records what was actually done, not
what looks best.

## Tools

| Tool | Used for |
|---|---|
| Claude Code (Anthropic), desktop app | Everything listed below so far |

Add any other tool here the moment it is first used.

## Log

Times in UTC.

| When | What the AI did | What the human did | How the output was checked |
|---|---|---|---|
| Fri 18 Dec, about 21:00 to 21:45 | Read the event page, the full brief, both earlier editions, the organiser's results pages and several past winning repositories. Summarised rules and patterns among past winners. Proposed three project ideas with strengths and risks, and recommended one | Asked for the research. Chose the ReDoS idea | Facts were read from the organiser's own pages. Links are in the sources file |
| Fri 18 Dec, about 21:45 | Proposed names | Chose "Sisyphus" and the repository name | Not applicable |
| Fri 18 Dec, about 21:50 to 22:00 | Wrote and ran throwaway timing commands against CPython 3.14.7 to check that the problem still exists and to learn the empty-iteration behaviour | Asked for thorough planning | Results are measurements. Recorded in the experiments file with method |
| Fri 18 Dec, about 22:00 to 23:00 | Wrote the planning documents in `docs/`: contest brief, product spec, dialect, theory, architecture, test plan, schedule, submission plan, risk register, experiments, this log | Set the commit identity rule. To review the documents | To be reviewed by the human. Statements marked as needing verification are listed in the open questions file |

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
