# Open questions

Things not yet settled. Each has an owner, a deadline, and what happens if nobody
decides.

## 1. Needs a human decision

| # | Question | Why it matters | Default if undecided | Decide by |
|---|---|---|---|---|
| Q1 | Solo, or a team of up to four? | Every member must register separately, and the submission form asks for each member's registered email. More hands also changes what tier 2 can include | **Answered 18 Dec:** solo entry. One registration, one email on the submission form. Tier 2 stays strictly optional | Done |
| Q2 | Has every participant filled in the registration form? | Not registered means not entered. Joining the Discord does not count | Do it now: https://tally.so/r/5Xb5RQ | Immediately |
| Q3 | Is the GitHub repository public? | It must be public for judging and stay public until 8 January 2027 | **Answered 18 Dec:** the repository URL responds to an anonymous request, so it is already public. Everything pushed is visible from the moment it is pushed | Done |
| Q4 | Should `docs/internal/` be committed? | It holds contest strategy: analysis of past winners and the judging panel, and the scoring rationale. Judges read the repository | Kept out by `.gitignore` | Before the first push of this branch |
| Q5 | How comfortable is the person submitting with automata theory? | Rule R7 requires being able to explain every part. The theory file is written as a study guide, and review time must be budgeted | Budget two hours across the build for reading and questions | During M3 |
| Q6 | Python floor: 3.9 or higher? | 3.9 covers the Python that ships with macOS developer tools. A higher floor would allow slightly cleaner code | 3.9 | M0 |
| Q7 | Which tool records the demo video, and where is it hosted? | The form needs a link that works without signing in | Any screen recorder. Unlisted upload on a mainstream video host | M7 |
| Q8 | Is the merge of `docs/planning` into `main` wanted before coding starts? | `main` is what judges clone | Merge once the documents have been reviewed | M0 |
| Q9 | PyPI name: `sisyphus` is taken. What do we publish under? | The plan is to publish on PyPI after the contest so people can install it and type `sisyphus` (product spec section 12) | **Answered 19 Dec:** `sisyphus-redos` as the distribution name, with the installed command still called `sisyphus`. Checked 19 December 2026 on https://pypi.org/pypi/sisyphus/json: `sisyphus` 0.0.1.4, "Lightweight task processing queue", two releases, last upload 19 November 2012; its listed home page https://github.com/mkorenkov/sisyphus returns 404. `sisyphus-redos`, `sisyphus-regex` and `sisyphus-cli` returned 404 (free) the same day. Reclaiming `sisyphus` is not practical: under PEP 541 (https://peps.python.org/pep-0541/) reusing an abandoned name for a different project needs, among other things, the owner unreachable (PyPI's maintainers try for up to six weeks), a notable existing project, and a reason why another name will not do. **Unverified:** whether the old package also imports as `sisyphus`; read its source distribution before the upload. Recheck that `sisyphus-redos` is free on the day of the upload | Before the PyPI upload, after the final submission |

## 2. Needs verification against a primary source

Nothing in this list may appear in the README as fact until it has been checked.

| # | Statement | Where it is used | How to verify |
|---|---|---|---|
| V1 | CPython's rule: once a loop has run its minimum, it may not start a new iteration at the position where its previous such iteration started | Theory 3.1, architecture `LOOP_ITER` | **Verified 19 December 2026.** `MAX_UNTIL` and `REPEAT` in `sre_lib.h` at [v3.14.0](https://github.com/python/cpython/blob/v3.14.0/Modules/_sre/sre_lib.h) and [v3.9.0](https://github.com/python/cpython/blob/v3.9.0/Modules/sre_lib.h). The matcher differential agrees with `re` on 3.10 to 3.14 |
| V2 | Lazy loops follow the same empty-iteration rule as greedy ones | Matcher | **Verified 19 December 2026.** `MIN_UNTIL` in the same files makes the same check |
| V3 | The exact text of the Stack Overflow 2016 and Cloudflare 2019 regexes | Incident corpus | Copy from each company's own post-mortem. Record the URL and date |
| V4 | Bibliographic details of the five references in the theory file | Theory section 12, README | Look up each paper |
| V5 | "No IDA implies finite ambiguity" applies to our automaton as stated | The `LINEAR` proof | **Verified 19 December 2026.** WS91 Theorem 3.1 (p. 333): an NFA is infinitely ambiguous if and only if it complies with (IDA), whose states must be *useful* (on some accepting path). Its NFAs have no ε-moves (p. 327). `T` has no ε-moves, and every state counts as accepting, so every reachable state is useful. EDA: Theorem 4.1 (p. 338). Read from a scan of the published article at https://fmazowiecki.github.io/course/WS91.pdf (the publisher's copy, doi 10.1016/0304-3975(91)90381-B, refused automated access). AMR08 Proposition 1 restates both for trim automata: https://arxiv.org/abs/0802.3254 |
| V6 | The polynomial degree characterisation by chains of IDA pairs | Degree prediction | **Verified 19 December 2026.** WS91 (IDA_d), p. 337, and Theorem 4.2, p. 338: states `r1, s1, ..., rd, sd` and words `v1, u2, v2, ..., ud, vd`, where each pair `(r, s)` is an IDA pair on its `v`, and `s(λ-1)` reaches `r(λ)` on the connecting word `u(λ)`. So consecutive pairs only have to be linked by a path, not share a state or component. The M3 review found the first implementation required a shared component (`a*a*b*b*` got degree 1); fixed. AMR08 Definition 2(c) states the same condition |
| V7 | Which CPython version introduced `\z`, and the exact behaviour of misplaced global flags per version | Dialect section 6 | Python changelogs. Then the CI matrix. Behaviour measured in CI on 19 December 2026: `\z` is rejected through 3.13 and accepted from 3.14; misplaced flags warn on 3.9 and 3.10 and are an error from 3.11. The changelog entries are still to be cited |
| V8 | The wording of each CPython syntax error message we mirror | Dialect section 5.1 | Trigger each one on the real interpreter in a test |
| V9 | Python's exact rules for octal escapes versus backreferences | Parser | Differential test |
| V10 | `str.isdecimal`, `str.isspace` and `str.isalnum` plus `_` reproduce `\d`, `\s`, `\w` exactly | Character sets | The full code point comparison test |

## 3. Technical decisions deferred to the build

| # | Question | Options | Decide when |
|---|---|---|---|
| T1 | Unanchored patterns such as `(a+)+` that are ambiguous but harmless: `LINEAR` or `UNPROVEN`? | (a) `UNPROVEN`, simple and honest. (b) `LINEAR` with a written argument that every state in the ambiguous region can succeed without consuming more input, plus tests | M4. Option (a) unless the argument for (b) is written and tested |
| T2 | Step budgets | Set from the measured speed of the reference matcher so a worst-case `check` stays under ten seconds | M2, once the matcher exists |
| T3 | Default for `--fail-on` | `polynomial` (any super-linear verdict fails) or `exponential` | M5. Leaning `polynomial`, since the Stack Overflow class is quadratic |
| T4 | Should `scan` treat `re.compile` as `search` or report all three modes? | `search` is the pessimistic single answer | M6 |
| T5 | Browser playground through a Python-in-the-browser runtime | Would give a live link. It loads a third-party runtime from a network address at view time, which is not a dependency of the program but should be stated plainly | Tier 2 only |
| T6 | Exact thresholds in the measurement rules | Values in the theory file are starting points | M4, tuned on the corpus and then frozen |
| T10 | Terminal interface (product spec section 13): how it is started, what it does after the banner, the smaller banner for terminals under 150 columns, the gradient's colours, and the design of the SISYPHUS lettering | Started by `python -m sisyphus tui`; banner, then the interactive prompt; under 150 columns, the lettering alone; if that is also too wide, the plain word | Before tier 2 starts |
| T9 | Worst-case analysis time and memory. With every loop counted, all inputs the three M3 reviews found end in a result or a named limit. The costliest reach the product search step limit: `(?:a{1000}|a{999})*` written out and `(?:\w{751}|\w{749})*` written out (about 2,000 and 3,000 characters) take 5.5 to 6.7 seconds per mode and peak at about 650 MB, measured by a reviewer on Python 3.10, 3.12 and 3.14 (19 December 2026). Pair-product nodes cost more than the step they are charged. Not every step costs the same, so the per-limit times in the product spec are only a guide | (a) Accept, and spend what is left of the ten seconds of T2 on measurement. (b) Lower `MAX_PRODUCT_STEPS` or `MAX_PAIR_NODES`, so that more patterns end `UNPROVEN`. Of 2,000 generated test patterns in both modes, the most any uses is 808,487 product steps and 11,828 pair nodes (19 December 2026), so halving the step limit would already turn some to `UNPROVEN`. (c) Charge each pair node more than one step | M4, with T2, once measurement's own cost is known |
| T8 | Large alternations inside a loop hit the product budget. `(?:ab0|ab1|...|ab149)*$`, 150 short words, ends `UNPROVEN` (analysis budget) after about 2.3 s; 100 words finish in about 1.4 s (measured 19 December 2026). The pair product from one state with `k` targets has `k^2` edges, so `k = 150` with 150 such states is about 3 million | (a) Accept: the answer is honest and fast, and the README says so. (b) Merge states with identical transitions before the pair product, which this shape has many of; needs its own soundness argument | After M5, only if time allows. (a) until then |
| T7 | Finite ambiguity with a huge constant. `(?:a?){30}a{30}` has no cycle in `T`, so it is finitely ambiguous and the theory says `LINEAR`, yet the matcher's work doubles with each `a?` in the pattern. Measured on the reference matcher, `(?:a?){n}a{n}` in `match` mode on `n - 1` letters `a`: 31,731 steps for n = 10, 2,818,035 for n = 16 (19 December 2026, while testing M3) | (a) Bound the constant from `T` (the most paths on any string, computable without cycles) and report `UNPROVEN` above a threshold. (b) Measure every pattern, even a finite one, and refuse `LINEAR` when the steps at the shortest length are already above a threshold | M4. One of the two before any `LINEAR` verdict ships |

## 4. Questions for the organisers

Ask on Discord only if the answer changes what we build.

| # | Question | Our working assumption |
|---|---|---|
| O1 | Do planning documents in the repository count toward anything, or against? | They are documentation. Neutral or mildly positive |
| O2 | Is a video required if the project runs from the README? | One "way to see it" is required. A video satisfies it |
| O3 | Must judges be able to run the tests offline? | Assume yes. The suite needs no network |
