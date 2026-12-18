# Sources

Everything consulted during planning. All pages were read on 18 December 2026.

## Contest

| Page | Used for |
|---|---|
| https://codeolympics.com/winter-2026/ | Event page: lanes, scoring, judges, rules, schedule, prizes |
| https://codeolympics.com/winter-2026/brief/ | Full brief: per-lane checks, submission requirements, questions and answers |
| https://codeolympics.com/winter-2026/sprint_count.py | The organiser's line counter. Not applicable to Precision, read for context |
| https://tally.so/r/5Xb5RQ | Registration form (link only, not opened) |
| https://tally.so/r/YjOzrd | Submission form (link only, not opened) |
| https://discord.com/invite/xfYPDZYqeh | Discord (link only, not joined during research) |

## Earlier editions and organiser

| Page | Used for |
|---|---|
| https://codeolympics.com/2026/ | Summer 2026 edition: format, rubric, winners, scores, judge quotes |
| https://codeolympics.com/winners | 2025 edition page: format, rubric, judges |
| https://www.raptors.dev/project/code-olympics-2026-elite-programming-championship | Summer 2026 results summary |
| https://www.raptors.dev/blog/no-frameworks-no-excuses-inside-code-olympics-2026 | Organiser's write-up of the Summer 2026 field |
| https://www.raptors.dev/project/code-olympics----no-frameworks-no-excuses-just-skill | 2025 results and judge quotes |
| https://uktechnews.co.uk/2025/12/15/code-olympics-2025-three-industry-veterans-reveal-what-constraints-expose-about-engineering-excellence/ | Three 2025 judges describing what they looked for |
| https://rank.raptors.dev/ | All-time winners board across 31 events, with repository links |
| https://zerodepshack.com/ | Zero Dependency hackathon, August 2026: rules and scoring |
| https://zerodepshack.com/projects/ | Zero Dependency results and winning project descriptions |
| https://www.raptors.dev/project/100-lines----every-line-counts-build-tools-that-matter | 100 Lines hackathon results |
| https://www.raptors.dev/blog/behind-the-scenes-building-the-100-lines-hackathon | Organiser's account of how 100 Lines was judged |

## Past winning repositories

READMEs read to see how winners presented their work.

| Repository | Event and placing |
|---|---|
| https://github.com/bethewarrior/SENTINEL | Code Olympics Summer 2026, first |
| https://github.com/gs-verified/Gambit | Code Olympics Summer 2026, second |
| https://github.com/aniket-3001/zql | Zero Dependency, first |
| https://github.com/choksi2212/zerodeps-hackk | Zero Dependency, fourth and Package Killer |

## Prior art on ReDoS

Found through search during idea vetting. Not yet read in depth.

| Source | Relevance |
|---|---|
| https://github.com/NicolaasWeideman/RegexStaticAnalysis | Java tool using EDA and IDA on the regex's automaton. The closest existing work |
| https://arxiv.org/pdf/2406.11618 | 2024 survey of ReDoS research and tools, including error rates of shape-based detectors |
| https://www.cs.utexas.edu/~isil/redos.pdf | Wüstholz et al., static detection with attack automata |

## Papers cited in the theory file

Cited from memory. Each must be looked up and its details confirmed before appearing in
the README. Tracked as V4 in [12-open-questions.md](12-open-questions.md).

- Weber and Seidl, "On the degree of ambiguity of finite automata", 1991.
- Allauzen, Mohri and Rastogi, "General algorithms for testing the ambiguity of finite
  automata", 2008.
- Weideman, van der Merwe, Berglund and Watson, "Analyzing matching time behavior of
  backtracking regular expression matchers by using ambiguity of NFA", 2016.
- Wüstholz, Olivo, Heule and Dillig, "Static detection of DoS vulnerabilities in
  programs that use regular expressions", 2017.

## To be added during the build

- CPython documentation for the `re` module, for syntax and semantics.
- CPython source for the regex engine's loop operators, for the empty-iteration rule.
- Python changelogs for 3.9 to 3.14, for version differences.
- The primary post-mortem or advisory for every entry in the incident corpus.
