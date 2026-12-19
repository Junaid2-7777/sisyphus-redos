# Sisyphus

**Precision · Code Olympics Winter Championship 2026**

Python 3.9+ · Standard library · [Test matrix](.github/workflows/ci.yml)

Sisyphus is a Python regular expression analyzer. This development build checks
syntax, supported features and size limits. The command line has no performance
assessment yet. A valid pattern therefore returns `UNPROVEN` and exit code 3.
Treat that as an open question. [C-01]

## Run it

From the repository root, run the whole suite with one command.

```sh
python -m unittest
```

If your Python launcher is called `python3` or `py -3`, substitute it for `python`.
To try a deliberate syntax error, run the following command. The asterisk
has nothing to repeat. The caret points at character 2, counting from zero.
The diagnostic goes to standard error and the command exits with code 2. [C-02]

```console
$ python -m sisyphus check "a|*b"
error: syntax: nothing to repeat
  a|*b
    ^ position 2
```

Run `python -m sisyphus` to enter patterns without shell quoting. Use `:help`
for the commands, `:mode match` to change the mode and `:quit` to leave. [C-03]

For scripts, give `check` one positional pattern, `--stdin` or
`--pattern-file FILE`. The last two read UTF-8 and remove one final line ending.
Add `--json` to receive a single object on standard output, including for
pattern rejections. [C-04]

## Try the edge cases

| Input | What to check |
|---|---|
| Empty | An empty file, an empty argument and empty stdin all give the empty pattern. [C-05] |
| Malformed | An invalid UTF-8 sequence reports its byte offset. Regex errors use character offsets. [C-06] |
| Huge | A bounded read stops before loading a large file in full. JSON uses `null` for the unavailable pattern. [C-07] |
| Ambiguous | The tests compare tricky brackets, braces and numeric escapes with Python's regex compiler. [C-08] |

## Limits

The input limits are 10,000 characters, 200 nested groups and 20,000 compiled
instructions. A rejection names the limit reached. [C-09]

The [dialect](docs/03-regex-dialect.md) lists unsupported constructs, including
backreferences, lookarounds, conditional groups, possessive quantifiers, atomic
groups, scoped flags, case-insensitive matching and `\z`. [C-10]
The performance report, measurement options and source scanning are incomplete.
The [product spec](docs/02-product-spec.md) distinguishes the current build
from the planned interface.

## Design and evidence

The project separates parsing, compilation and presentation so that a formatting
change can be tested with a hand-written result. The tests compare syntax with
the running interpreter's `re.compile`, use independent instruction counts for
size boundaries and compare output bytes across hash seeds. [C-11]
See the [claims and tests](docs/CLAIMS.md) and [architecture](docs/05-architecture.md).

## AI use

Junaid Ahamed chose the project and made the scope and interface decisions.
Claude Code helped research the contest, plan the design and write most of the
core code, tests and documentation. Codex wrote the command-line validation,
prompt, report formatting, related tests and this README. The
[AI usage log](docs/11-ai-usage-log.md) records the checks and remaining review.
