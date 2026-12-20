# Regex dialect

Sisyphus reads Python `re` patterns written as `str`. This file lists what is supported,
what is rejected, and how every rejection reads.

## 1. The governing rule

The parser is not allowed to have its own opinion about what a valid Python regex is.
CPython's `re.compile` is the authority, and a differential test enforces three things
on every pattern in the corpus and every pattern the fuzzer generates:

1. If Sisyphus accepts a pattern, `re.compile` accepts it.
2. If `re.compile` rejects a pattern, Sisyphus rejects it as a **syntax** error.
3. If `re.compile` accepts a pattern and Sisyphus rejects it, the rejection is
   **unsupported** or **too large**, never **syntax**.

Wherever this file describes an edge case of Python's syntax, treat it as the behaviour
we expect to find. If the differential test disagrees with this file, the test wins and
this file is corrected.

Known version differences are listed in section 6.

## 2. Supported in tier 1

### 2.1 Characters

| Syntax | Meaning |
|---|---|
| Any character that is not special | Itself |
| `.` | Any character except `\n`. With flag `s`, any character |
| `\` followed by a non-alphanumeric ASCII character | That character, literally |
| `\a \f \n \r \t \v \\` | The usual control characters and backslash |
| `\xhh` | Code point from exactly two hex digits |
| `\uXXXX` | Code point from exactly four hex digits |
| `\UXXXXXXXX` | Code point from exactly eight hex digits, at most `0010FFFF` |
| `\N{NAME}` | Named Unicode character, looked up with `unicodedata` |
| `\0`, `\0d`, `\0dd`, `\ddd` | Octal escapes as Python defines them, value at most `0o377` |
| `\d \D` | Unicode decimal digits, and everything else. With flag `a`, `[0-9]` |
| `\s \S` | Unicode whitespace, and everything else. With flag `a`, `[ \t\n\r\f\v]` |
| `\w \W` | Unicode alphanumerics plus `_`, and everything else. With flag `a`, `[a-zA-Z0-9_]` |

The Unicode sets for `\d`, `\s` and `\w` are built from the same character predicates
CPython's engine uses, and a test compares our sets with `re` for every one of the
1,114,112 code points.

### 2.2 Character classes

| Syntax | Meaning |
|---|---|
| `[abc]` | Any listed character |
| `[a-z]` | Inclusive range |
| `[^...]` | Negation |
| `[]abc]`, `[^]abc]` | A `]` directly after `[` or `[^` is literal |
| `[a\-z]`, `[-az]`, `[az-]` | Literal `-` when escaped, first or last |
| `[\d\s\w]`, `[\D\S\W]` | Class escapes inside a class |
| `[\b]` | Backspace, only inside a class |
| All character escapes from 2.1 | Same meaning inside a class |

Special characters other than `\`, `]`, `^` (first) and `-` are literal inside a class.

### 2.3 Groups and alternation

| Syntax | Meaning |
|---|---|
| `(...)` | Capturing group |
| `(?:...)` | Non-capturing group |
| `(?P<name>...)` | Named capturing group |
| `(?#...)` | Comment, ignored |
| `a\|b` | Alternation, left alternative tried first |
| Empty alternative, `(a\|)` | Matches the empty string |

#### 2.3.1 How CPython rewrites an alternation, and why Sisyphus copies it

CPython's parser rewrites every alternation of two or more branches before compiling
it, in `_parse_sub`. The code is the same on 3.9 and 3.10
([Lib/sre_parse.py](https://raw.githubusercontent.com/python/cpython/3.9/Lib/sre_parse.py))
and on 3.11 and later
([Lib/re/_parser.py](https://raw.githubusercontent.com/python/cpython/3.12/Lib/re/_parser.py)).
It applies at the top level, in every group body and in lookaround bodies, but not to
the two arms of a conditional, which are read without it. Each branch is the item list
`_parse` returns, and `_parse` has already spliced every non-capturing group without
flags into it, so a group's items take part:

1. **Common prefix.** While every branch is non-empty and starts with an item equal to
   the first branch's first item, that item moves out in front of the alternation.
   `ab|ac` becomes `a(?:b|c)`, and `a|a` becomes `a` followed by an alternation of two
   empty branches, which still doubles the backtracking.
2. **One set.** If every branch left is one literal or one set that is not negated,
   the alternation becomes one set: `\d|\w` becomes `[\d\w]`, `a|[bc]` becomes `[abc]`.

Items are equal as CPython's parse tuples are. A character and a one-character class
are equal (`[a]` and `a`, `\x61` and `a`), `[a-a]` is not (it is a range), `^` and `\A`
are not (different codes, even though both mean start of string without flag `m`).
Groups, repeats and anything else that holds a subpattern never equal anything, so
`(a)|(a)` and `a*|a*` keep both branches. `.` and negated classes are never folded into
a set.

Sisyphus applies both rewrites with the same rules, so the reference matcher sees the
branches CPython's engine runs. Without them `^(?:\d|\w)+$` would keep two
overlapping branches and be measured as exponential, though CPython runs it in linear
time on one set. `tests/test_parser_branches.py` compares the parse trees with CPython's
own `re._parser.parse` (`sre_parse.parse` on 3.9 and 3.10).

### 2.4 Quantifiers

| Greedy | Lazy | Meaning |
|---|---|---|
| `*` | `*?` | Zero or more |
| `+` | `+?` | One or more |
| `?` | `??` | Zero or one |
| `{m}` | `{m}?` | Exactly `m` |
| `{m,}` | `{m,}?` | `m` or more |
| `{,n}` | `{,n}?` | Zero to `n` |
| `{m,n}` | `{m,n}?` | `m` to `n` |

A `{` that does not begin a well-formed quantifier is a literal `{`. Examples expected to
be literal: `a{`, `a{}`, `a{x}`, `a{1,2`, `{}` on its own. `a{,}` is a quantifier, the same
as `a*` (checked against `re`). Whitespace is not skipped inside braces under flag `x`.

### 2.5 Anchors

| Syntax | Meaning |
|---|---|
| `^` | Start of string. With flag `m`, also after each `\n` |
| `$` | End of string, or just before a `\n` that is the last character. With flag `m`, also before each `\n` |
| `\A` | Start of string only |
| `\Z` | End of string only |

### 2.6 Flags

Given with `--flags` or as a leading `(?...)` group at the very start of the pattern.

| Flag | Name | Effect |
|---|---|---|
| `a` | ASCII | `\d \s \w \b` use ASCII definitions |
| `m` | MULTILINE | Changes `^` and `$` as above |
| `s` | DOTALL | `.` matches `\n` |
| `x` | VERBOSE | Unescaped whitespace is ignored outside classes, and `#` starts a comment to end of line |
| `u` | UNICODE | Accepted and ignored. It is the default for `str` patterns |

## 3. Supported in tier 1b

| Syntax | Meaning |
|---|---|
| `\b` | Word boundary: exactly one of the neighbouring characters is a `\w` character. The string edges count as non-word |
| `\B` | Not a word boundary |

`\b` and `\B` are already built: the parser, the program, the reference matcher (checked against `re`) and the automaton all handle them. If tier 1b is cut anyway, they move to the rejected list in section 4 with the feature name `word boundary`, and that support has to be taken out of the code and tests.

## 4. Rejected as unsupported

Valid Python, deliberately not modelled. Each gets its own feature name in the error, and
each has a test.

| Syntax | Feature name in the error | Why it is out |
|---|---|---|
| `\1` to `\99`, `(?P=name)` | `backreference` | Not regular. The analysis in [04-theory.md](04-theory.md) does not apply |
| `(?=...)`, `(?!...)` | `lookahead` | Needs a different automaton model |
| `(?<=...)`, `(?<!...)` | `lookbehind` | Same |
| `(?(id)yes\|no)` | `conditional group` | Depends on capture state |
| `*+`, `++`, `?+`, `{m,n}+` | `possessive quantifier` | Tier 2. Cuts backtracking, which needs priority-aware analysis |
| `(?>...)` | `atomic group` | Tier 2, same reason |
| Flag `i`, `(?i)` | `IGNORECASE flag` | Tier 2. Needs CPython's exact case-equivalence tables |
| `(?i:...)`, `(?-i:...)`, any `(?flags:...)` | `scoped flags` | Tier 2 |
| `\z` | `\z escape` | New in recent CPython. Write `\Z` instead. See section 6 |
| A `bytes` pattern | `bytes pattern` | Only reachable through `scan`. The scanner reports it and moves on |

## 5. Error messages

Every rejection has a kind and a message. When it has a position, the pattern is echoed
with a caret under that position. Some rejections have no position: the pattern length
and compiled program size limits, `i` given through `--flags`, and the syntax errors
CPython reports without one (marked "no position" in section 5.1, plus "looks too much
behind" and a number too long for `int()`, section 6). These print no echo and no caret;
an unsupported one still ends with its "Sisyphus does not analyse" line. Positions are zero-based character offsets into the pattern as given.

```
error: syntax: nothing to repeat
  a|*b
    ^ position 2
```

```
error: unsupported: backreference
  (a+)\1
      ^ position 4
  Sisyphus does not analyse backreferences. See "Limits" in the README.
```

```
error: too large: pattern length is 15,204, the limit is 10,000
```

Rules:

- One error per pattern. A syntax error always wins, even over an unsupported construct
  earlier in the pattern, because rule 2 of section 1 says a pattern `re.compile`
  rejects is reported as a syntax error. Among syntax errors, the one CPython reports.
  Then the nesting depth limit, then the first unsupported construct in reading order.
  The only exception is the pattern length limit, which is checked before any parsing.
- The pattern is echoed with non-printable characters escaped, and the caret position is
  adjusted so that it still points at the right character.
- Patterns longer than 200 characters are shown as a 60-character window around the
  position, with `...` at the cut ends.
- Exit code 2. The message goes to standard error. With `--json`, the same information
  goes to standard output as the `error` object.

### 5.1 Syntax errors

Messages follow CPython's wording where it has one, so that searching for the message
finds Python's documentation.

| Trigger | Message |
|---|---|
| `(a` | missing ), unterminated subpattern |
| `a)` | unbalanced parenthesis |
| `[a` | unterminated character set |
| `[z-a]` | bad character range z-a |
| `[\d-x]` | bad character range \d-x |
| `*a`, `a\|*`, `(*)`, `^*` | nothing to repeat |
| `a**`, `a+*`, `a{2}{3}` | multiple repeat |
| `a{3,1}` | min repeat greater than max repeat |
| `a{99999999999}` | the repetition number is too large |
| `\q`, `\e` and other unknown ASCII-letter escapes | bad escape \q |
| Pattern ends with a single `\` | bad escape (end of pattern) |
| `\x1` | incomplete escape \x1 |
| `\xzz` | incomplete escape \x (only the hex digits found are quoted) |
| `\u12` | incomplete escape \u12 |
| `\U00110000` | bad escape \U00110000 |
| `\N{NO SUCH NAME}` | undefined character name 'NO SUCH NAME' |
| `\N` without braces | missing { |
| `\N{` at the end | missing character name |
| `\N{LATIN` unterminated | missing }, unterminated name |
| `\400` and above | octal escape value \400 outside of range 0-0o377 |
| `(?` at end, `(?Z...)` | unexpected end of pattern, or unknown extension ?Z |
| `(?P<>a)`, `(?P<1a>a)` | missing group name, or bad character in group name '1a' |
| `(?P<n>a)(?P<n>b)` | redefinition of group name 'n' as group 2; was group 1 |
| `(?P<n` | missing >, unterminated name |
| `(?#abc` | missing ), unterminated comment |
| `a(?s)b` | global flags not at the start of the expression |
| `(?z)` | unknown extension ?z. "unknown flag" only follows a real flag letter, as in `(?az)` |
| `(?L)` | bad inline flags: cannot use 'L' flag with a str pattern. CPython rejects it for every `str` pattern, so it is a syntax error, not an unsupported feature |
| `(?t)` | unknown extension ?t. The template flag was removed in 3.13; see section 6 |
| `(?a)(?u)` | ASCII and UNICODE flags are incompatible (no position: CPython raises `ValueError` here) |
| `(?<=a\|bb)` | look-behind requires fixed-width pattern (no position: CPython finds this while compiling) |
| `\1` with no group 1, `(?(2)a)` | invalid group reference 1 (or 2) |
| `(a\1)` | cannot refer to an open group |
| `(?P=n)` with no group `n` | unknown group name 'n' |
| `(?(0)a)` | bad group number |
| `(?Px)`, `(?<x)` | unknown extension ?Px, unknown extension ?<x |
| `(?m`, `(?-`, `(?-m` | missing -, : or ), missing flag, missing : |
| `(?au)` | bad inline flags: flags 'a', 'u' and 'L' are incompatible |
| `(?-a:x)` | bad inline flags: cannot turn off flags 'a', 'u' and 'L' |
| `(?m-m:x)` | bad inline flags: flag turned on and off |
| `()(?(1)a\|b\|c)` | conditional backref with more than two branches |
| `(?<=(a)\1)` | cannot refer to group defined in the same lookbehind subpattern |
| `--flags q` | Not a pattern error. Usage error from the command line |

### 5.2 Hostile input that is not a regex problem

| Input | Behaviour |
|---|---|
| Empty pattern | Valid. Matches the empty string. Verdict `LINEAR` |
| Pattern of only whitespace | Valid, literal whitespace (ignored only under flag `x`) |
| Lone surrogate code points | Accepted as characters. Shown escaped in output |
| NUL characters | Accepted as characters. Shown as `\x00` |
| Pattern given as bytes that are not valid UTF-8 (file or stdin) | `error: input is not valid UTF-8 at byte N`. Exit code 2 |
| `--pattern-file` that does not exist or is a directory | One-line error naming the path. Exit code 2 |
| Pattern longer than the limit | `too large`, before any parsing work is done |
| Thousands of nested groups | `too large: nesting depth`, with no recursion error |
| `(((...)))` deep enough to break a recursive parser | Same. The parser uses an explicit stack |
| `a{1000000}` | Parses, and compiles to one counted loop, the same size as `a*`: counted repeats are not unrolled in the program. The analysis widens it ([05-architecture.md](05-architecture.md) section 6.3) |
| `(a{1,50}){1,50}` | Parses. The analysis writes the outer repeat out as 50 copies and widens the inner one to `a+`, because 50 times 50 copies is over the budget of 64. See [05-architecture.md](05-architecture.md) section 6.3 |

## 6. Version differences

The [Python 3.11 release notes](https://docs.python.org/3.11/whatsnew/3.11.html)
record the restriction on global inline flags and the addition of atomic
groups and possessive quantifiers. The [3.14 release notes](https://docs.python.org/3.14/whatsnew/3.14.html)
and the [re reference](https://docs.python.org/3.14/library/re.html) document
`\z`. These boundaries describe CPython. The browser's compatibility note
checks the running compiler independently and leaves the dialect unchanged.

CPython's `re` has changed between 3.9 and 3.14. The differential test runs on every
version in the CI matrix and consults a small table of known differences so that a
change in CPython does not show up as a bug in Sisyphus.

| Construct | Before | Changed in | From then on | Sisyphus, on every version |
|---|---|---|---|---|
| Possessive quantifiers, atomic groups | Syntax error | 3.11 | Accepted | Unsupported |
| Global flags not at the start, `a(?s)b` | Deprecation warning, then accepted | 3.11 | Syntax error | Syntax error |
| Lookbehind wider than `0xFFFFFFFF` characters | look-behind requires fixed-width pattern | 3.11 | looks too much behind | "looks too much behind" |
| Conditional group number that `int()` reads but is not plain ASCII digits, `(?(+1)a)` | Accepted | 3.12 | Bad character in group name | Syntax error |
| Conditional group number longer than `int()`'s 4,300-digit limit | Bad character in group name, at the first digit | 3.12 | `int()`'s `ValueError`, no position | The running `int()`'s message, no position |
| `(?t)` template flag | Accepted | 3.13 | Unknown extension ?t | Syntax error |
| `\U` with a value of `0x80000000` or more | `OverflowError`, no position | 3.13 | Bad escape | Syntax error "bad escape" |
| `\z` | Bad escape | 3.14 | Accepted, same as `\Z` | Unsupported |
| `\B` on the empty string (a matching difference) | Never matches | 3.14 | Matches | Matches |
| Group spans after backtracking out of a lazy loop, `(a*)+?a` on `a` (a matching difference) | A group can keep a start from an abandoned path: group 1 is `(1, 0)` | 3.11 | Spans as the successful path left them: `(0, 0)` | As 3.11 and later |

Two facts about `int()` sit outside the table because Sisyphus and `re` agree on them
on every interpreter. A repeat count longer than 4,300 digits makes `re` raise
`int()`'s own `ValueError`, and Sisyphus reports the running `int()`'s message, whose
wording gained "digits" in 3.11. And the digit limit is a security fix that arrived
in patch releases: 3.9.13, which macOS and Windows CI install for 3.9, has none. There
the number is read, and the pattern gets the ordinary error for a number that large.

Verified locally on 18 December 2026 against CPython 3.10.22, 3.12.15 and 3.14.7, and
in CI on 19 December 2026 (GitHub Actions runs 50409344807 and 50410667908) against
3.9.13, 3.9.25, 3.10.11, 3.10.22, 3.11.9, 3.11.18, 3.12.10, 3.12.16, 3.13.17, 3.13.18,
3.14.10 and 3.14.11. Every boundary in the "Changed in" column is between two adjacent
minor versions that were both run. The two matching rows were measured locally on
3.10.22, 3.11.17, 3.12.15, 3.13.16 and 3.14.7 and in CI (run 50418923281) on the same
twelve interpreters as above; they live in `MATCH_VERSION_TABLE` in `tests/test_matcher_vs_re.py`. The table in `tests/support.py` is the source of truth.

## 7. Semantics the reference matcher must reproduce

These decide match results and the number of paths, so each is a named test.

| Rule | Example and expected result from `re` |
|---|---|
| Alternation is ordered, first success wins | `a\|ab` on `ab` matches `a` |
| Greedy loops take as much as possible, then give back | `a*a` on `aaa` matches `aaa` |
| Lazy loops take as little as possible | `a*?a` on `aaa` matches `a` |
| A loop may complete one empty iteration, then must stop | `(a*)*` on `b` matches empty with group 1 = `''` (measured, see [10-experiments.md](10-experiments.md)) |
| A lazy loop with an empty-capable body | `(a*)*?` on `aa` matches empty with group 1 unset (measured) |
| `$` before a final newline | `a$` on `a\n` matches at 0 to 1 |
| `\Z` only at the very end | `a\Z` on `a\n` does not match |
| `.` and newline | `a.b` on `a\nb` does not match without flag `s` |
| `^` in the middle of a pattern is an assertion, not a literal | `a^b` never matches |
| `search` tries start positions left to right | `b+` on `abb` matches 1 to 3 |
| Empty pattern | Matches at 0 to 0 |
