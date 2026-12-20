# Sources

Everything consulted during planning and the build. Pages in the planning sections were read on 18 December 2026; later reads carry their own date.

## Contest

| Page | Used for |
|---|---|
| https://codeolympics.com/winter-2026/ | Event page: lanes, scoring, judges, rules, schedule, prizes |
| https://codeolympics.com/winter-2026/brief/ | Full brief: per-lane checks, submission requirements, questions and answers |
| https://codeolympics.com/winter-2026/sprint_count.py | The organiser's line counter. Not applicable to Precision, read for context |
| https://tally.so/r/5Xb5RQ | Registration form (link only, not opened) |
| https://tally.so/r/YjOzrd | Submission form opened 20 Dec 2026. Submission fields and attestations recorded in [the plan](08-submission-plan.md) |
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

Cited from memory at planning time. Each must be looked up and its details confirmed
before appearing in the README. Tracked as V4 in [12-open-questions.md](12-open-questions.md).
Weber and Seidl 1991 and Allauzen, Mohri and Rastogi 2008 have since been read (see
"Read during the build"); the other two have not.

- Weber and Seidl, "On the degree of ambiguity of finite automata", 1991.
- Allauzen, Mohri and Rastogi, "General algorithms for testing the ambiguity of finite
  automata", 2008.
- Weideman, van der Merwe, Berglund and Watson, "Analyzing matching time behavior of
  backtracking regular expression matchers by using ambiguity of NFA", 2016.
- Wüstholz, Olivo, Heule and Dillig, "Static detection of DoS vulnerabilities in
  programs that use regular expressions", 2017.

## Read during the build

| Source | Read | Used for |
|---|---|---|
| https://github.com/python/cpython/blob/v3.14.0/Modules/_sre/sre_lib.h | 19 Dec 2026 | Empty-iteration rule in `MAX_UNTIL`, `MIN_UNTIL` and `REPEAT` (V1, V2; theory section 3.1) |
| https://github.com/python/cpython/blob/v3.9.0/Modules/sre_lib.h | 19 Dec 2026 | The same rule on 3.9 (V1, V2) |
| https://fmazowiecki.github.io/course/WS91.pdf | 19 Dec 2026 | Weber and Seidl 1991, scan of the published article: theorems 3.1, 4.1, 4.2 and (IDA_d) (V5, V6). The publisher's copy, doi 10.1016/0304-3975(91)90381-B, refused automated access |
| https://arxiv.org/abs/0802.3254 | 19 Dec 2026 | Allauzen, Mohri and Rastogi 2008: Proposition 1 and Definition 2(c) (V5, V6) |
| https://pypi.org/pypi/sisyphus/json | 19 Dec 2026 | The name `sisyphus` is taken (Q9). The same JSON page for `sisyphus-redos`, `sisyphus-regex` and `sisyphus-cli` returned 404 |
| https://github.com/mkorenkov/sisyphus | 19 Dec 2026 | Home page listed by the existing `sisyphus` package; returns 404 (Q9) |
| https://peps.python.org/pep-0541/ | 19 Dec 2026 | Rules for reclaiming an abandoned PyPI name (Q9) |
| https://docs.python.org/3/howto/curses.html | 19 Dec 2026 | The Windows build of Python has no `curses` (product spec section 13) |
| https://learn.microsoft.com/en-us/windows/console/console-virtual-terminal-sequences | 19 Dec 2026 | Virtual terminal mode and 24-bit colour sequences on Windows (product spec section 13) |
| https://no-color.org/ | 19 Dec 2026 | The `NO_COLOR` convention (product spec section 13) |
| https://docs.python.org/3.11/whatsnew/3.11.html | 20 Dec 2026 | Global inline flags, atomic groups and possessive quantifiers (V7) |
| https://docs.python.org/3.14/whatsnew/3.14.html | 20 Dec 2026 | Addition of the `\z` escape (V7) |
| https://docs.python.org/3.14/library/re.html | 20 Dec 2026 | Compilation, scoped flags and the `\z` boundary |

## Still to be added during the build

- The primary post-mortem or advisory for every entry in the incident corpus.
