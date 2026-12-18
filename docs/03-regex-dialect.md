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
be literal: `a{`, `a{}`, `a{x}`, `a{1,2`, `{}` on its own.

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

If tier 1b does not land, `\b` and `\B` move to the rejected list in section 4 with the
feature name `word boundary`.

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
| Flag `L`, `(?L)` | `LOCALE flag` | Only valid for bytes patterns |
| `\z` | `\z escape` | New in recent CPython. Write `\Z` instead. See section 6 |
| A `bytes` pattern | `bytes pattern` | Only reachable through `scan`. The scanner reports it and moves on |

## 5. Error messages

Every rejection has the same four parts: kind, message, the pattern, and a caret under
the position. Positions are zero-based character offsets into the pattern as given.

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

- One error per pattern: the first one in reading order.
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
| `\x1`, `\xzz` | incomplete escape \x1 |
| `\u12` | incomplete escape \u12 |
| `\U00110000` | bad escape \U00110000 |
| `\N{NO SUCH NAME}` | undefined character name 'NO SUCH NAME' |
| `\N` without braces, `\N{` unterminated | missing {, or missing }, unterminated name |
| `\400` and above | octal escape value \400 outside of range 0-0o377 |
| `(?` at end, `(?Z...)` | unexpected end of pattern, or unknown extension ?Z |
| `(?P<>a)`, `(?P<1a>a)` | missing group name, or bad character in group name '1a' |
| `(?P<n>a)(?P<n>b)` | redefinition of group name 'n' as group 2; was group 1 |
| `(?P<n` | missing >, unterminated name |
| `(?#abc` | missing ), unterminated comment |
| `a(?s)b` | global flags not at the start of the expression |
| `(?z)` | unknown flag |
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
| `a{1000000}` | Parses. Hits the program-size limit: `too large` |
| `(a{1,50}){1,50}` | Parses. Analysis widens it. See [05-architecture.md](05-architecture.md) section 6.3 |

## 6. Version differences

CPython's `re` has changed between 3.9 and 3.14. The differential test runs on every
version in the CI matrix and consults a small table of known differences so that a
change in CPython does not show up as a bug in Sisyphus.

| Construct | 3.9, 3.10 | 3.11 and later | Sisyphus |
|---|---|---|---|
| Possessive quantifiers, atomic groups | Syntax error | Accepted | Unsupported on every version |
| Global flags not at the start, `a(?s)b` | Deprecation warning | Syntax error | Syntax error on every version |
| `\z` | Bad escape | Accepted from the version that added it | Unsupported on every version |

Each row will be checked against the real interpreters when the CI matrix first runs.
The first two rows are from the Python changelog as we remember it. The `\z` row needs
the exact version confirmed. Until then this table is a list of things to verify, and
the test table in code is the source of truth.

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
