"""Pattern text -> syntax tree.

Invariant: ``parse`` returns a tree only for a pattern CPython's ``re.compile`` accepts
and that uses nothing outside the supported dialect. Every rejection is one of three
kinds, decided in this order:

1. **syntax**: ``re.compile`` would reject the pattern. Message and position are
   CPython's. This wins even when an unsupported construct comes earlier, because a
   judge comparing against ``re`` must never see "unsupported" for a pattern Python
   itself refuses. So unsupported constructs are parsed fully, recorded, and only
   reported once the whole pattern is known to be valid.
2. **too large**: the pattern is longer than the length limit (checked first, before
   any parsing work) or nests groups deeper than the depth limit.
3. **unsupported**: valid Python that Sisyphus does not model, named, at the position
   where the construct starts. The first one in reading order is reported.

Where CPython versions disagree (docs/03-regex-dialect.md section 6), Sisyphus follows
3.12 and later, except that possessive quantifiers, atomic groups and ``\\z`` are
unsupported on every version.

There is no recursion: open groups live on an explicit stack of frames, so nesting depth
is bounded by memory, not by the interpreter's stack.

Some checks happen after the last character, in the order CPython makes them: the
ASCII/UNICODE flag clash, a stray ``)``, conditional references to groups that never
appear, then lookbehind widths, which CPython only checks when compiling.

Every alternation is rewritten as CPython's parser rewrites it (common first items
moved in front, one-character branches merged into one set; docs/03-regex-dialect.md
section 2.3.1), so the tree has the branches CPython's engine runs. Widths are taken
before the rewrite, which never changes them.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from sisyphus import limits, syntax
from sisyphus.charset import CharSet
from sisyphus.errors import PatternError, RegexSyntaxError, TooLarge, UnsupportedFeature
from sisyphus.scanner import DIGITS, ItemKey, Scanner, read_class, read_escape

# CPython's own bounds, identical on every supported version for MAXREPEAT and on 3.11+
# for MAXGROUPS (3.10 allows 2**31 - 1; only absurd group numbers notice).
MAXREPEAT = 4294967295
MAXGROUPS = 1073741823
MAXCODE = 4294967295

SPECIAL_CHARS = frozenset(".\\[{()*+?^$|")
QUANTIFIER_CHARS = frozenset("*+?{")
VERBOSE_WHITESPACE = frozenset(" \t\n\r\v\f")
INLINE_FLAGS = frozenset("imsxauL")
TYPE_FLAGS = frozenset("auL")
FLAG_LIST_END = frozenset(")-:")
ACCEPTED_FLAG_ARGUMENTS = frozenset("aimsux")

# What the last item of a sequence is, which decides whether a quantifier may follow.
ATOM = "atom"
ANCHOR = "anchor"  # CPython's AT codes: ^ $ \A \Z \z \b \B. Never repeatable
REPEAT = "repeat"  # a quantifier directly after another is "multiple repeat"

# Frame kinds: what an open ( turned out to be.
TOP = "top"
CAPTURE = "capture"
NON_CAPTURE = "non-capture"
LOOKAHEAD = "lookahead"
LOOKBEHIND = "lookbehind"
ATOMIC = "atomic"
SCOPED = "scoped"
CONDITIONAL = "conditional"

# Width is (min, max) characters matched, max None meaning unbounded. CPython needs it
# only to refuse variable-width lookbehind, but refusing is a syntax error, so it must
# be computed exactly as CPython does.
Width = Tuple[int, Optional[int]]


class _Item:
    """One item of a sequence. ``key`` is CPython's parse-time item for it (see
    ``scanner.ItemKey``), or None when CPython's item holds a subpattern and so never
    equals another. ``spliced`` is set only for a non-capturing group: the items
    CPython splices into the enclosing branch in its place."""

    __slots__ = ("node", "kind", "width", "key", "spliced")

    def __init__(
        self,
        node: syntax.Node,
        kind: str,
        width: Width,
        key: Optional[ItemKey] = None,
        spliced: Optional[List["_Item"]] = None,
    ) -> None:
        self.node = node
        self.kind = kind
        self.width = width
        self.key = key
        self.spliced = spliced


class _Branch:
    """A finished alternative: its items, and where its text starts."""

    __slots__ = ("items", "start")

    def __init__(self, items: List[_Item], start: int) -> None:
        self.items = items
        self.start = start


class _Frame:
    """An open group, or the whole pattern. ``branches`` holds finished alternatives;
    ``items`` is the alternative being read."""

    __slots__ = (
        "kind",
        "start",
        "verbose",
        "branches",
        "items",
        "branch_start",
        "group_index",
        "group_name",
        "saved_lookbehind_groups",
    )

    def __init__(self, kind: str, start: int, verbose: bool, content_start: int) -> None:
        self.kind = kind
        self.start = start
        self.verbose = verbose
        self.branches: List[_Branch] = []
        self.items: List[_Item] = []
        self.branch_start = content_start
        self.group_index: Optional[int] = None
        self.group_name: Optional[str] = None
        self.saved_lookbehind_groups: Optional[int] = None


def parse(pattern: str, flags: str = "") -> syntax.ParsedPattern:
    """Parse ``pattern`` under ``flags`` (letters from ``amsxu``; ``i`` is accepted
    here and reported as unsupported). Raises a ``PatternError`` subclass."""
    unknown = set(flags) - ACCEPTED_FLAG_ARGUMENTS
    if unknown:
        raise ValueError("unknown flag letters: %s" % "".join(sorted(unknown)))
    if len(pattern) > limits.MAX_PATTERN_LENGTH:
        raise TooLarge(
            limits.LIMIT_NAMES["MAX_PATTERN_LENGTH"],
            len(pattern),
            limits.MAX_PATTERN_LENGTH,
        )
    return _Parser(pattern, flags).run()


def _to_int(digits: str) -> int:
    """int() as CPython's parser calls it. Python limits int() to 4,300 digits by
    default, and re.compile lets that ValueError through, so its text becomes the
    syntax error, with no position, exactly as re reports it."""
    try:
        return int(digits)
    except ValueError as err:
        raise RegexSyntaxError(str(err), None) from None


def _sequence_width(items: List[_Item]) -> Width:
    lo, hi = 0, 0
    for item in items:
        lo += item.width[0]
        hi = None if hi is None or item.width[1] is None else hi + item.width[1]
    return lo, hi


def _repeat_width(body: Width, low: int, high: Optional[int]) -> Width:
    body_lo, body_hi = body
    if high == 0 or body_hi == 0:
        return body_lo * low, 0
    if high is None or body_hi is None:
        return body_lo * low, None
    return body_lo * low, body_hi * high


def _either_width(first: Width, second: Width) -> Width:
    hi = None if first[1] is None or second[1] is None else max(first[1], second[1])
    return min(first[0], second[0]), hi


def _sequence(items: List[_Item], start: int) -> Tuple[syntax.Node, Width]:
    """A sequence as a node: Empty at ``start``, the one item, or a Cat."""
    if not items:
        node: syntax.Node = syntax.Empty(start=start, end=start)
    elif len(items) == 1:
        node = items[0].node
    else:
        node = syntax.Cat(
            tuple(item.node for item in items),
            start=items[0].node.start,
            end=items[-1].node.end,
        )
    return node, _sequence_width(items)


def _branch_end(branch: _Branch) -> int:
    return branch.items[-1].node.end if branch.items else branch.start


def _flatten(items: List[_Item]) -> List[_Item]:
    """The items as CPython's _parse leaves them: every non-capturing group replaced
    by its own items. ``spliced`` lists are already flat, so one level suffices."""
    flat: List[_Item] = []
    for item in items:
        if item.spliced is None:
            flat.append(item)
        else:
            flat.extend(item.spliced)
    return flat


def _is_set_item(key: Optional[ItemKey]) -> bool:
    """Whether CPython may fold this item into a merged set: a literal, or a set
    that is not negated."""
    if key is None:
        return False
    return key[0] == "LITERAL" or (key[0] == "IN" and key[1][0][0] != "NEGATE")


def _rewrite_alternation(branches: List[_Branch]) -> Optional[List[_Item]]:
    """CPython's two rewrites of an alternation (_parse_sub in Lib/sre_parse.py on
    3.9 and 3.10, Lib/re/_parser.py on 3.11 and later), on branches of non-capturing
    groups spliced flat as CPython's _parse leaves them.

    1. While every branch is non-empty and starts with an item equal to the first
       branch's first item, that item moves in front, taken from the first branch.
    2. If every branch left is one literal or one non-negated set, the whole rest
       becomes one set.

    Returns the items that replace the alternation, or None when neither rewrite
    applies, so the caller can keep the branches as written."""
    flat = [_flatten(branch.items) for branch in branches]
    shortest = min(len(items) for items in flat)
    prefix_length = 0
    while prefix_length < shortest:
        key = flat[0][prefix_length].key
        if key is None or any(items[prefix_length].key != key for items in flat[1:]):
            break
        prefix_length += 1
    rests = [items[prefix_length:] for items in flat]
    mergeable = all(len(rest) == 1 and _is_set_item(rest[0].key) for rest in rests)
    if prefix_length == 0 and not mergeable:
        return None
    result = flat[0][:prefix_length]
    if mergeable:
        result.append(_merge_sets([rest[0] for rest in rests]))
        return result
    options: List[syntax.Node] = []
    for branch, items, rest in zip(branches, flat, rests):
        # An empty rest sits where the moved prefix ended in its own branch.
        start = items[prefix_length - 1].node.end if prefix_length else branch.start
        options.append(_sequence(rest, start)[0])
    width = _sequence_width(rests[0])
    for rest in rests[1:]:
        width = _either_width(width, _sequence_width(rest))
    node = syntax.Alt(tuple(options), start=options[0].start, end=options[-1].end)
    result.append(_Item(node, ATOM, width))
    return result


def _merge_sets(items: List[_Item]) -> _Item:
    """One set item from single-item branches, as CPython builds (IN, _uniq(set))."""
    members: List[ItemKey] = []
    charsets: List[CharSet] = []
    for item in items:
        key = item.key
        members.extend([key] if key[0] == "LITERAL" else key[1])  # type: ignore[index]
        charsets.append(item.node.charset)  # type: ignore[union-attr]
    charset = charsets[0]
    # Identical sets are common (a hostile \w|\d|\w|...) and each union of a
    # Unicode category walks hundreds of intervals, so each distinct set joins once.
    for extra in dict.fromkeys(charsets[1:]):
        charset = charset.union(extra)
    node = syntax.Char(charset, start=items[0].node.start, end=items[-1].node.end)
    return _Item(node, ATOM, (1, 1), ("IN", tuple(dict.fromkeys(members))))


class _Parser:
    def __init__(self, pattern: str, flags: str) -> None:
        self.flags = set(flags) - {"u"}
        self.unicode_flag = "u" in flags
        self.scanner = Scanner(pattern)
        self.stack = [_Frame(TOP, 0, "x" in flags, 0)]
        # Group bookkeeping, indexed by group number; slot 0 stands for the whole match
        # so that numbers line up. A width of None means the group is still open.
        self.group_widths: List[Optional[Width]] = [None]
        self.group_names: Dict[str, int] = {}
        # Like CPython: the group count when the outermost open lookbehind began.
        self.lookbehind_groups: Optional[int] = None
        # Conditional group numbers not yet known to exist, with where each was named.
        self.forward_condition_refs: Dict[int, int] = {}
        self.lookbehind_widths: List[Tuple[int, Width]] = []
        # Problems that are not syntax errors, held until the pattern is known to be
        # valid: (position, error). Position -1 sorts the flags argument first.
        self.deferred: List[Tuple[int, PatternError]] = []
        if "i" in flags:
            self.deferred.append((-1, UnsupportedFeature("IGNORECASE flag", None)))
        self.depth_reported = False

    # ----- driver -----------------------------------------------------------------

    def run(self) -> syntax.ParsedPattern:
        scanner = self.scanner
        stray_close = False
        while True:
            frame = self.stack[-1]
            token = scanner.next
            if token is None:
                break
            if token == "|":
                self._alternative_separator(frame)
                continue
            if token == ")":
                if frame.kind == TOP:
                    stray_close = True
                    break
                scanner.get()
                self._close_group(frame)
                continue
            scanner.get()
            if frame.verbose and self._skip_verbose(token):
                continue
            self._read_unit(frame, token)

        if len(self.stack) > 1:
            raise RegexSyntaxError(
                "missing ), unterminated subpattern", self.stack[-1].start
            )
        return self._finish(stray_close)

    def _read_unit(self, frame: _Frame, token: str) -> None:
        start = self.scanner.tell() - len(token)
        if token[0] == "\\":
            self._escape(frame, token, start)
        elif token not in SPECIAL_CHARS:
            code_point = ord(token)
            key = ("LITERAL", code_point)
            self._append_char(frame, CharSet.single(code_point), start, key)
        elif token == "[":
            charset, key = read_class(self.scanner, self._ascii())
            self._append_char(frame, charset, start, key)
        elif token in QUANTIFIER_CHARS:
            self._quantifier(frame, token, start)
        elif token == ".":
            dot = CharSet.ANY if "s" in self.flags else CharSet.ANY.subtract(
                CharSet.single(ord("\n"))
            )
            self._append_char(frame, dot, start, ("ANY",))
        elif token == "(":
            self._open_group(frame, start)
        elif token == "^":
            kind = syntax.LINE_START if "m" in self.flags else syntax.BOS
            self._append_anchor(frame, kind, start, token)
        else:  # "$"
            kind = syntax.LINE_END if "m" in self.flags else syntax.DOLLAR
            self._append_anchor(frame, kind, start, token)

    def _skip_verbose(self, token: str) -> bool:
        """Under flag x, whitespace and #-comments outside classes are not part of the
        pattern. Returns True if ``token`` was skipped."""
        if token in VERBOSE_WHITESPACE:
            return True
        if token == "#":
            while True:
                skipped = self.scanner.get()
                if skipped is None or skipped == "\n":
                    return True
        return False

    def _ascii(self) -> bool:
        return "a" in self.flags

    def _defer(self, position: int, error: PatternError) -> None:
        self.deferred.append((position, error))

    # ----- items ------------------------------------------------------------------

    def _append_char(
        self, frame: _Frame, charset: CharSet, start: int, key: ItemKey
    ) -> None:
        node = syntax.Char(charset, start=start, end=self.scanner.tell())
        frame.items.append(_Item(node, ATOM, (1, 1), key))

    def _append_anchor(self, frame: _Frame, kind: str, start: int, written: str) -> None:
        # Keyed by the text written, not by ``kind``: ^ and \A are both BOS without
        # flag m, but CPython's items differ (AT_BEGINNING, AT_BEGINNING_STRING), so
        # CPython never factors one against the other.
        node = syntax.Assert(kind, start=start, end=self.scanner.tell())
        frame.items.append(_Item(node, ANCHOR, (0, 0), ("AT", _ANCHOR_CODES[written])))

    def _append_placeholder(self, frame: _Frame, start: int, width: Width) -> None:
        """Stand-in for an unsupported construct. It is never returned, because the
        deferred error is raised first, but it must behave like the real construct for
        the rest of the parse: every one CPython allows here may be repeated, and its
        width counts towards an enclosing lookbehind."""
        node = syntax.Empty(start=start, end=self.scanner.tell())
        frame.items.append(_Item(node, ATOM, width))

    def _escape(self, frame: _Frame, token: str, start: int) -> None:
        result = read_escape(self.scanner, token, self._ascii())
        if result[0] == "char":
            self._append_char(frame, result[1], start, result[2])
        elif result[0] == "anchor":
            if token == "\\z":
                self._defer(start, UnsupportedFeature("\\z escape", start))
            self._append_anchor(frame, _ANCHOR_ESCAPES[token], start, token)
        else:
            self._backreference(frame, result[1], start)

    def _backreference(self, frame: _Frame, group: int, start: int) -> None:
        escape_length = self.scanner.tell() - start
        if group >= len(self.group_widths):
            raise self.scanner.error("invalid group reference %d" % group, escape_length - 1)
        if self.group_widths[group] is None:
            raise self.scanner.error("cannot refer to an open group", escape_length)
        self._check_lookbehind_reference(group)
        self._defer(start, UnsupportedFeature("backreference", start))
        self._append_placeholder(frame, start, self.group_widths[group])

    def _check_lookbehind_reference(self, group: int) -> None:
        if self.lookbehind_groups is None:
            return
        if group >= len(self.group_widths) or self.group_widths[group] is None:
            raise self.scanner.error("cannot refer to an open group")
        if group >= self.lookbehind_groups:
            raise self.scanner.error(
                "cannot refer to group defined in the same lookbehind subpattern"
            )

    # ----- quantifiers ------------------------------------------------------------

    def _quantifier(self, frame: _Frame, token: str, start: int) -> None:
        scanner = self.scanner
        after_token = scanner.tell()
        if token == "?":
            low, high = 0, 1
        elif token == "*":
            low, high = 0, None
        elif token == "+":
            low, high = 1, None
        else:
            bounds = self._braces(after_token)
            if bounds is None:
                brace = ord("{")
                key = ("LITERAL", brace)
                self._append_char(frame, CharSet.single(brace), start, key)
                return
            low, high = bounds

        last = frame.items[-1] if frame.items else None
        if last is None or last.kind == ANCHOR:
            raise RegexSyntaxError("nothing to repeat", start)
        if last.kind == REPEAT:
            raise RegexSyntaxError("multiple repeat", start)

        greedy = True
        if scanner.match("?"):
            greedy = False
        elif scanner.match("+"):
            self._defer(start, UnsupportedFeature("possessive quantifier", start))
        node = syntax.Repeat(
            last.node, low, high, greedy, start=last.node.start, end=scanner.tell()
        )
        frame.items[-1] = _Item(node, REPEAT, _repeat_width(last.width, low, high))

    def _braces(self, after_brace: int) -> Optional[Tuple[int, Optional[int]]]:
        """Read ``{m,n}`` after its ``{``. Returns None, with the scanner back just
        after the ``{``, when the text is not a well-formed quantifier; Python then
        treats the ``{`` as a literal."""
        scanner = self.scanner
        if scanner.next == "}":
            return None
        low_digits = ""
        while scanner.next in DIGITS:
            low_digits += scanner.get()
        if scanner.match(","):
            high_digits = ""
            while scanner.next in DIGITS:
                high_digits += scanner.get()
        else:
            high_digits = low_digits
        if not scanner.match("}"):
            scanner.seek(after_brace)
            return None
        low, high = 0, None
        too_large = "the repetition number is too large"
        if low_digits:
            low = _to_int(low_digits)
            if low >= MAXREPEAT:
                raise RegexSyntaxError(too_large, after_brace - 1)
        if high_digits:
            high = _to_int(high_digits)
            if high >= MAXREPEAT:
                raise RegexSyntaxError(too_large, after_brace - 1)
            if high < low:
                raise RegexSyntaxError("min repeat greater than max repeat", after_brace)
        return low, high

    # ----- groups -----------------------------------------------------------------

    def _open_group(self, frame: _Frame, start: int) -> None:
        scanner = self.scanner
        kind = CAPTURE
        name = None
        verbose = frame.verbose
        if scanner.match("?"):
            marker = scanner.get()
            if marker is None:
                raise scanner.error("unexpected end of pattern")
            if marker == "P":
                if scanner.match("<"):
                    name = scanner.get_until(">", "group name")
                    self._check_group_name(name)
                elif scanner.match("="):
                    self._named_backreference(frame, start)
                    return
                else:
                    other = scanner.get()
                    if other is None:
                        raise scanner.error("unexpected end of pattern")
                    raise scanner.error("unknown extension ?P" + other, len(other) + 2)
            elif marker == ":":
                kind = NON_CAPTURE
            elif marker == "#":
                self._skip_comment(start)
                return
            elif marker in ("=", "!"):
                kind = LOOKAHEAD
                self._defer(start, UnsupportedFeature("lookahead", start))
            elif marker == "<":
                other = scanner.get()
                if other is None:
                    raise scanner.error("unexpected end of pattern")
                if other not in ("=", "!"):
                    raise scanner.error("unknown extension ?<" + other, len(other) + 2)
                kind = LOOKBEHIND
                self._defer(start, UnsupportedFeature("lookbehind", start))
            elif marker == "(":
                self._open_conditional(frame, start)
                return
            elif marker == ">":
                kind = ATOMIC
                self._defer(start, UnsupportedFeature("atomic group", start))
            elif marker in INLINE_FLAGS or marker == "-":
                added, removed, is_global = self._inline_flags(marker)
                if is_global:
                    self._global_flags(frame, added, start)
                    return
                kind = SCOPED
                self._defer(start, UnsupportedFeature("scoped flags", start))
                verbose = (verbose or "x" in added) and "x" not in removed
            else:
                raise scanner.error("unknown extension ?" + marker, len(marker) + 1)

        new_frame = _Frame(kind, start, verbose, scanner.tell())
        if kind == CAPTURE:
            new_frame.group_index = len(self.group_widths)
            new_frame.group_name = name
            self.group_widths.append(None)
            if name is not None:
                if name in self.group_names:
                    raise scanner.error(
                        "redefinition of group name %r as group %d; was group %d"
                        % (name, new_frame.group_index, self.group_names[name]),
                        len(name) + 1,
                    )
                self.group_names[name] = new_frame.group_index
        if kind == LOOKBEHIND:
            new_frame.saved_lookbehind_groups = self.lookbehind_groups
            if self.lookbehind_groups is None:
                self.lookbehind_groups = len(self.group_widths)
        self._push(new_frame)

    def _push(self, frame: _Frame) -> None:
        depth = len(self.stack)
        if depth > limits.MAX_NESTING_DEPTH and not self.depth_reported:
            self.depth_reported = True
            self._defer(
                frame.start,
                TooLarge(
                    limits.LIMIT_NAMES["MAX_NESTING_DEPTH"],
                    depth,
                    limits.MAX_NESTING_DEPTH,
                    frame.start,
                ),
            )
        self.stack.append(frame)

    def _check_group_name(self, name: str) -> None:
        if not name.isidentifier():
            raise self.scanner.error(
                "bad character in group name %r" % name, len(name) + 1
            )

    def _named_backreference(self, frame: _Frame, start: int) -> None:
        scanner = self.scanner
        name = scanner.get_until(")", "group name")
        self._check_group_name(name)
        group = self.group_names.get(name)
        if group is None:
            raise scanner.error("unknown group name %r" % name, len(name) + 1)
        if self.group_widths[group] is None:
            raise scanner.error("cannot refer to an open group", len(name) + 1)
        self._check_lookbehind_reference(group)
        self._defer(start, UnsupportedFeature("backreference", start))
        self._append_placeholder(frame, start, self.group_widths[group])

    def _skip_comment(self, start: int) -> None:
        scanner = self.scanner
        while True:
            if scanner.next is None:
                raise RegexSyntaxError("missing ), unterminated comment", start)
            if scanner.get() == ")":
                return

    def _open_conditional(self, frame: _Frame, start: int) -> None:
        scanner = self.scanner
        condition = scanner.get_until(")", "group name")
        back = len(condition) + 1
        if not (condition.isdecimal() and condition.isascii()):
            self._check_group_name(condition)
            group = self.group_names.get(condition)
            if group is None:
                raise scanner.error("unknown group name %r" % condition, back)
        else:
            group = _to_int(condition)
            if group == 0:
                raise scanner.error("bad group number", back)
            if group >= MAXGROUPS:
                raise scanner.error("invalid group reference %d" % group, back)
            self.forward_condition_refs.setdefault(group, scanner.tell() - back)
        self._check_lookbehind_reference(group)
        self._defer(start, UnsupportedFeature("conditional group", start))
        self._push(_Frame(CONDITIONAL, start, frame.verbose, scanner.tell()))

    def _inline_flags(self, letter: str) -> Tuple[set, set, bool]:
        """Read a flag group after its ``(?``, given its first letter. Returns the
        flags turned on, the flags turned off, and whether it was a global group
        ``(?flags)`` rather than a scoped ``(?flags:...)``."""
        scanner = self.scanner
        added: set = set()
        removed: set = set()
        if letter != "-":
            while True:
                if letter == "L":
                    raise scanner.error(
                        "bad inline flags: cannot use 'L' flag with a str pattern"
                    )
                added.add(letter)
                if letter in TYPE_FLAGS and len(added & TYPE_FLAGS) > 1:
                    raise scanner.error(
                        "bad inline flags: flags 'a', 'u' and 'L' are incompatible"
                    )
                letter = scanner.get()
                if letter is None:
                    raise scanner.error("missing -, : or )")
                if letter in FLAG_LIST_END:
                    break
                if letter not in INLINE_FLAGS:
                    message = "unknown flag" if letter.isalpha() else "missing -, : or )"
                    raise scanner.error(message, len(letter))
        if letter == ")":
            return added, removed, True
        if letter == "-":
            letter = scanner.get()
            if letter is None:
                raise scanner.error("missing flag")
            if letter not in INLINE_FLAGS:
                message = "unknown flag" if letter.isalpha() else "missing flag"
                raise scanner.error(message, len(letter))
            while True:
                if letter in TYPE_FLAGS:
                    raise scanner.error(
                        "bad inline flags: cannot turn off flags 'a', 'u' and 'L'"
                    )
                removed.add(letter)
                letter = scanner.get()
                if letter is None:
                    raise scanner.error("missing :")
                if letter == ":":
                    break
                if letter not in INLINE_FLAGS:
                    message = "unknown flag" if letter.isalpha() else "missing :"
                    raise scanner.error(message, len(letter))
        if added & removed:
            raise scanner.error("bad inline flags: flag turned on and off", 1)
        return added, removed, False

    def _global_flags(self, frame: _Frame, added: set, start: int) -> None:
        # Global flags must precede everything else, so the flags in force never
        # change after the first character is parsed. That is what lets nodes be
        # built with their flags already applied.
        at_start = frame.kind == TOP and not frame.branches and not frame.items
        if not at_start:
            raise RegexSyntaxError("global flags not at the start of the expression", start)
        if "i" in added:
            self._defer(start, UnsupportedFeature("IGNORECASE flag", start))
        if "u" in added:
            self.unicode_flag = True
        self.flags |= added - {"u", "i"}
        frame.verbose = "x" in self.flags

    # ----- alternatives and closing ----------------------------------------------

    def _alternative_separator(self, frame: _Frame) -> None:
        if frame.kind == CONDITIONAL and frame.branches:
            # The second | of a conditional; CPython reports it before reading it.
            raise self.scanner.error("conditional backref with more than two branches")
        self.scanner.get()
        frame.branches.append(_Branch(frame.items, frame.branch_start))
        frame.items = []
        frame.branch_start = self.scanner.tell()

    def _frame_branches(self, frame: _Frame) -> List[_Branch]:
        return frame.branches + [_Branch(frame.items, frame.branch_start)]

    def _frame_body(self, frame: _Frame) -> Tuple[syntax.Node, Width, List[_Item]]:
        """The body of a finished group or of the whole pattern: its tree, its width,
        and the items CPython would splice in its place if it is a non-capturing
        group."""
        branches = self._frame_branches(frame)
        if len(branches) == 1:
            items = branches[0].items
            node, width = _sequence(items, branches[0].start)
            return node, width, _flatten(items)
        width = _sequence_width(branches[0].items)
        for branch in branches[1:]:
            width = _either_width(width, _sequence_width(branch.items))
        rewritten = _rewrite_alternation(branches)
        if rewritten is None:
            node: syntax.Node = syntax.Alt(
                tuple(_sequence(b.items, b.start)[0] for b in branches),
                start=branches[0].start,
                end=_branch_end(branches[-1]),
            )
            return node, width, [_Item(node, ATOM, width)]
        return _sequence(rewritten, branches[0].start)[0], width, rewritten

    def _close_group(self, frame: _Frame) -> None:
        self.stack.pop()
        parent = self.stack[-1]
        end = self.scanner.tell()
        if frame.kind == CONDITIONAL:
            # CPython reads each arm with _parse, not _parse_sub, so a conditional's
            # arms are never rewritten.
            branches = self._frame_branches(frame)
            yes_width = _sequence_width(branches[0].items)
            if len(branches) == 2:
                width = _either_width(yes_width, _sequence_width(branches[1].items))
            else:
                width = (0, yes_width[1])
            self._append_placeholder(parent, frame.start, width)
            return
        body, width, spliced = self._frame_body(frame)
        if frame.kind == CAPTURE:
            self.group_widths[frame.group_index] = width
            node: syntax.Node = syntax.Group(
                body, frame.group_index, frame.group_name, start=frame.start, end=end
            )
            parent.items.append(_Item(node, ATOM, width))
        elif frame.kind == NON_CAPTURE:
            # The Group node stays for its span, and a quantifier repeats it whole;
            # ``spliced`` is what an enclosing alternation compares instead.
            node = syntax.Group(body, None, None, start=frame.start, end=end)
            parent.items.append(_Item(node, ATOM, width, spliced=spliced))
        elif frame.kind in (LOOKAHEAD, LOOKBEHIND):
            if frame.kind == LOOKBEHIND:
                self.lookbehind_widths.append((frame.start, width))
                if frame.saved_lookbehind_groups is None:
                    self.lookbehind_groups = None
            self._append_placeholder(parent, frame.start, (0, 0))
        else:  # ATOMIC, SCOPED
            self._append_placeholder(parent, frame.start, width)

    # ----- end of pattern ---------------------------------------------------------

    def _finish(self, stray_close: bool) -> syntax.ParsedPattern:
        if "a" in self.flags and self.unicode_flag:
            raise RegexSyntaxError("ASCII and UNICODE flags are incompatible", None)
        if stray_close:
            raise self.scanner.error("unbalanced parenthesis")
        for group, position in self.forward_condition_refs.items():
            if group >= len(self.group_widths):
                raise RegexSyntaxError("invalid group reference %d" % group, position)
        # CPython checks lookbehinds while compiling, walking the tree in order, so
        # the one that opens first is reported first.
        for _, (low, high) in sorted(self.lookbehind_widths):
            if low > MAXCODE:
                raise RegexSyntaxError("looks too much behind", None)
            if low != high:
                raise RegexSyntaxError("look-behind requires fixed-width pattern", None)
        if self.deferred:
            # A size limit outranks any unsupported construct; within a kind, the
            # first in reading order wins.
            self.deferred.sort(
                key=lambda entry: (not isinstance(entry[1], TooLarge), entry[0])
            )
            raise self.deferred[0][1]

        tree, _, _ = self._frame_body(self.stack[0])
        names = tuple(sorted(self.group_names.items(), key=lambda pair: pair[1]))
        return syntax.ParsedPattern(
            tree=tree,
            flags="".join(sorted(self.flags & set("amsx"))),
            group_count=len(self.group_widths) - 1,
            group_names=names,
        )


# CPython's AT code for each way of writing an anchor, which its parser compares.
# \z is AT_END_STRING like \Z on 3.14, the only version that knows it; Sisyphus rejects
# it anyway.
_ANCHOR_CODES = {
    "^": "AT_BEGINNING",
    "$": "AT_END",
    "\\A": "AT_BEGINNING_STRING",
    "\\Z": "AT_END_STRING",
    "\\z": "AT_END_STRING",
    "\\b": "AT_BOUNDARY",
    "\\B": "AT_NON_BOUNDARY",
}

_ANCHOR_ESCAPES = {
    "\\A": syntax.BOS,
    "\\Z": syntax.EOS,
    "\\z": syntax.EOS,
    "\\b": syntax.WORD_BOUNDARY,
    "\\B": syntax.NOT_WORD_BOUNDARY,
}
