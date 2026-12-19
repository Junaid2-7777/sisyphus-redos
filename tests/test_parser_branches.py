"""Alternations are rewritten exactly as CPython's parser rewrites them.

CPython's ``_parse_sub`` (Lib/sre_parse.py on 3.9 and 3.10, Lib/re/_parser.py on 3.11
and later) changes every alternation of two or more branches before compiling it:

1. While every branch is non-empty and every branch starts with an item equal to the
   first branch's first item, that item is moved out in front of the alternation.
2. If every branch left is then exactly one literal or one non-negated set, the
   alternation becomes a single set.

Each branch is the item list ``_parse`` returns, and ``_parse`` ends by splicing every
non-capturing group without flags into its branch, so a group's items take part in
step 1. The reference matcher must see the branches CPython's engine sees, or it counts
backtracking paths CPython never takes (``^(?:\\d|\\w)+$``) or misses ones it does.

Sources, read for this test:
https://raw.githubusercontent.com/python/cpython/3.9/Lib/sre_parse.py
https://raw.githubusercontent.com/python/cpython/3.12/Lib/re/_parser.py

The oracle is CPython's own parse tree, taken from the running interpreter. Expected
shapes are derived from it alone, never from Sisyphus. Both trees are mapped into one
neutral shape: characters become the set of probe code points they match, groups and
repeats keep their numbers, non-capturing groups are transparent (CPython splices them
or, under a quantifier, unwraps them; neither changes what matches).
"""

from __future__ import annotations

import random
import re
import unittest
import warnings
from typing import FrozenSet, Iterable, List, Set, Tuple

try:
    from re import _parser as sre_parse  # 3.11 and later
except ImportError:  # 3.9 and 3.10
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        import sre_parse  # type: ignore[no-redef]

from sisyphus import syntax
from sisyphus.charset import CharSet
from sisyphus.errors import PatternError, UnsupportedFeature
from sisyphus.parser import parse
from tests.support import FUZZ_SEED, fuzz_count, re_flag_bits

C = sre_parse  # the opcode and code constants live in the parser module's namespace

# Code points every character shape is probed on: all of ASCII, Latin-1 corners, and
# characters on which \d, \s and \w differ between Unicode and ASCII.
BASE_PROBES = frozenset(
    list(range(0, 128))
    + [
        0x85,
        0xA0,
        0xB2,  # superscript two: not a decimal digit
        0xE9,
        0xFF,
        0x0660,  # ARABIC-INDIC DIGIT ZERO
        0x2028,
        0x3000,
        0xD800,
        0xFF10,  # FULLWIDTH DIGIT ZERO
        0x1D7CE,  # MATHEMATICAL BOLD DIGIT ZERO
        0x10FFFF,
    ]
)

# CPython's category names, mapped to the escape that means the same set; ``re``
# itself then decides membership.
CATEGORY_ESCAPES = {
    "CATEGORY_DIGIT": r"\d",
    "CATEGORY_NOT_DIGIT": r"\D",
    "CATEGORY_SPACE": r"\s",
    "CATEGORY_NOT_SPACE": r"\S",
    "CATEGORY_WORD": r"\w",
    "CATEGORY_NOT_WORD": r"\W",
}


def _at_name(code_name: str, multiline: bool) -> str:
    """What an AT code asserts, in words shared with Sisyphus's assertion kinds. The
    meanings are the ones the ``re`` documentation gives for ^ $ \\A \\Z \\b \\B."""
    return {
        "AT_BEGINNING": "line start" if multiline else "string start",
        "AT_BEGINNING_STRING": "string start",
        "AT_END": "line end" if multiline else "end or before final newline",
        "AT_END_STRING": "string end",
        "AT_BOUNDARY": "word boundary",
        "AT_NON_BOUNDARY": "not word boundary",
    }[code_name]


SISYPHUS_ASSERT_NAMES = {
    syntax.BOS: "string start",
    syntax.LINE_START: "line start",
    syntax.LINE_END: "line end",
    syntax.DOLLAR: "end or before final newline",
    syntax.EOS: "string end",
    syntax.WORD_BOUNDARY: "word boundary",
    syntax.NOT_WORD_BOUNDARY: "not word boundary",
}


def _name(constant: object) -> str:
    return getattr(constant, "name", str(constant))


def _maxrepeat(value: int):
    return None if value == C.MAXREPEAT else value


def _sre_members(items: Iterable, probes: Set[int]) -> None:
    """Add every literal and range end of a CPython parse, and its neighbours, to
    ``probes``, so that a set differing at its edge is seen."""
    pending = list(items)
    while pending:
        op, av = pending.pop()
        name = _name(op)
        points: List[int] = []
        if name in ("LITERAL", "NOT_LITERAL"):
            points = [av]
        elif name == "IN":
            for member_op, member_av in av:
                if _name(member_op) == "LITERAL":
                    points.append(member_av)
                elif _name(member_op) == "RANGE":
                    points.extend(member_av)
        elif name == "BRANCH":
            for branch in av[1]:
                pending.extend(branch)
        elif name == "SUBPATTERN":
            pending.extend(av[-1])
        elif name in ("MAX_REPEAT", "MIN_REPEAT"):
            pending.extend(av[2])
        for point in points:
            probes.update(p for p in (point - 1, point, point + 1) if 0 <= p <= 0x10FFFF)


class _SreShaper:
    """``bits`` are the flags in force after parsing, inline flag groups included."""

    def __init__(self, bits: int, probes: FrozenSet[int]) -> None:
        self.bits = bits
        self.probes = sorted(probes)

    def _category(self, name: str, point: int) -> bool:
        escape = CATEGORY_ESCAPES[name]
        return re.fullmatch(escape, chr(point), self.bits & re.ASCII) is not None

    def _matches(self, op_name: str, av, point: int) -> bool:
        if op_name == "LITERAL":
            return point == av
        if op_name == "NOT_LITERAL":
            return point != av
        if op_name == "ANY":
            return bool(self.bits & re.DOTALL) or point != 0x0A
        negate = False
        found = False
        for member_op, member_av in av:
            member = _name(member_op)
            if member == "NEGATE":
                negate = True
            elif member == "LITERAL":
                found = found or point == member_av
            elif member == "RANGE":
                found = found or member_av[0] <= point <= member_av[1]
            elif member == "CATEGORY":
                found = found or self._category(_name(member_av), point)
            else:
                raise AssertionError("unexpected set member %s" % member)
        return found != negate

    def sequence(self, items) -> tuple:
        shapes: List[tuple] = []
        for op, av in items:
            name = _name(op)
            if name == "SUBPATTERN" and av[0] is None:
                shapes.extend(_splice(self.sequence(av[-1])))
                continue
            shapes.append(self.item(name, av))
        return _seal(shapes)

    def item(self, name: str, av) -> tuple:
        if name in ("LITERAL", "NOT_LITERAL", "ANY", "IN"):
            return (
                "char",
                frozenset(p for p in self.probes if self._matches(name, av, p)),
            )
        if name == "AT":
            return ("at", _at_name(_name(av), bool(self.bits & re.MULTILINE)))
        if name == "BRANCH":
            return ("alt", tuple(self.sequence(branch) for branch in av[1]))
        if name == "SUBPATTERN":
            return ("group", av[0], self.sequence(av[-1]))
        if name in ("MAX_REPEAT", "MIN_REPEAT"):
            low, high, body = av
            return (
                "repeat",
                low,
                _maxrepeat(high),
                name == "MAX_REPEAT",
                self.sequence(body),
            )
        raise AssertionError("no shape for %s" % name)


def _splice(shape: tuple) -> List[tuple]:
    if shape[0] == "empty":
        return []
    if shape[0] == "cat":
        return list(shape[1])
    return [shape]


def _seal(shapes: List[tuple]) -> tuple:
    if not shapes:
        return ("empty",)
    if len(shapes) == 1:
        return shapes[0]
    return ("cat", tuple(shapes))


def _sisyphus_shape(node: syntax.Node, probes: FrozenSet[int]) -> tuple:
    ordered = sorted(probes)

    def shape(node: syntax.Node) -> tuple:
        if isinstance(node, syntax.Empty):
            return ("empty",)
        if isinstance(node, syntax.Char):
            return ("char", frozenset(p for p in ordered if node.charset.contains(p)))
        if isinstance(node, syntax.Assert):
            return ("at", SISYPHUS_ASSERT_NAMES[node.kind])
        if isinstance(node, syntax.Alt):
            return ("alt", tuple(shape(option) for option in node.options))
        if isinstance(node, syntax.Repeat):
            return ("repeat", node.min, node.max, node.greedy, shape(node.body))
        if isinstance(node, syntax.Group):
            body = shape(node.body)
            return body if node.index is None else ("group", node.index, body)
        assert isinstance(node, syntax.Cat)
        shapes: List[tuple] = []
        for item in node.items:
            shapes.extend(_splice(shape(item)))
        return _seal(shapes)

    return shape(node)


def cpython_parse(pattern: str, flags: str = ""):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return sre_parse.parse(pattern, re_flag_bits(flags))


def cpython_shape(pattern: str, flags: str = "") -> Tuple[tuple, FrozenSet[int]]:
    """CPython's shape of ``pattern``, and the probes it was taken on; pass those to
    ``tree_shape`` for a comparable shape of a Sisyphus tree."""
    cpython = cpython_parse(pattern, flags)
    probes: Set[int] = set(BASE_PROBES)
    _sre_members(cpython, probes)
    frozen = frozenset(probes)
    return _SreShaper(cpython.state.flags, frozen).sequence(cpython), frozen


def tree_shape(tree: syntax.Node, probes: FrozenSet[int]) -> tuple:
    return _sisyphus_shape(tree, probes)


def shapes_of(pattern: str, flags: str = "") -> Tuple[tuple, tuple]:
    """(CPython's shape, Sisyphus's shape) of ``pattern``."""
    expected, probes = cpython_shape(pattern, flags)
    return expected, tree_shape(parse(pattern, flags).tree, probes)


def cpython_has_branch(pattern: str, flags: str = "") -> bool:
    pending = list(cpython_parse(pattern, flags))
    while pending:
        op, av = pending.pop()
        name = _name(op)
        if name == "BRANCH":
            return True
        if name == "SUBPATTERN":
            pending.extend(av[-1])
        elif name in ("MAX_REPEAT", "MIN_REPEAT"):
            pending.extend(av[2])
    return False


def sisyphus_has_alt(pattern: str, flags: str = "") -> bool:
    pending: List[syntax.Node] = [parse(pattern, flags).tree]
    while pending:
        node = pending.pop()
        if isinstance(node, syntax.Alt):
            return True
        if isinstance(node, syntax.Cat):
            pending.extend(node.items)
        elif isinstance(node, (syntax.Group, syntax.Repeat)):
            pending.append(node.body)
    return False


# Every pattern here is compared, shape for shape, with CPython's parse. Comments say
# which rule the pattern exercises; what the right shape is comes from CPython.
SHAPE_CASES = [
    # Step 2: branches that are one literal or one non-negated set become one set.
    ("a|b", ""),
    ("a|b|c", ""),
    (r"\d|\w", ""),
    (r"\d|\w", "a"),
    (r"\s|x", ""),
    (r"\D|\W", ""),
    ("a|[bc]", ""),
    ("[a-c]|[x-z]|q", ""),
    (r"[\d]|[\s]", ""),
    (r"a|[bc]|\d", ""),
    ("[a-]|b", ""),
    (r"\n|\t|\x41|\u00e9|\101|\.", ""),
    (r"[\b]|a", ""),
    ("[]]|a", ""),
    ("(?:a)|b", ""),
    ("(?:a|b)|c", ""),
    # Step 2 refused: negated sets, dot, anchors, anything longer than one item.
    ("[^a]|b", ""),
    ("[^ab]|c", ""),
    (".|a", ""),
    (".|a", "s"),
    ("a|bc", ""),
    ("a*|b", ""),
    ("(a)|b", ""),
    (r"a|\b", ""),
    # Step 1: a common first item moves in front.
    ("ab|ac", ""),
    ("abc|abd", ""),
    ("ab|ab", ""),
    ("a|a", ""),
    ("a|a|a", ""),
    (".|.", ""),
    (r"\d|\d", ""),
    (r"(?:x\da|x[\d][ab])", ""),
    ("[a]b|ab", ""),
    ("[aa]b|ab", ""),
    ("[ab]c|[aab]d", ""),
    (r"[ab]c|[a\x62]d", ""),
    ("[ba]c|[ab]d", ""),
    ("[a-a]b|ab", ""),
    ("[a-a]b|[a-a]c", ""),
    ("[^a]b|[^a]c", ""),
    ("[^ab]x|[^ab]y", ""),
    (r"\x61b|ab", ""),
    (r"\.a|[.]b", ""),
    (r"\b|\b", ""),
    (r"\bx|\by", ""),
    (r"\Bx|\By", ""),
    ("^a|^b", ""),
    ("^a|^b", "m"),
    (r"^a|\Aa", ""),
    (r"^a|\Aa", "m"),
    (r"$|\Z", ""),
    ("a$|b$", ""),
    # Never equal: groups, repeats and other items that hold a subpattern.
    ("(a)|(a)", ""),
    ("a*|a*", ""),
    ("a+b|a+c", ""),
    ("(?:a*)|(?:a*)", ""),
    ("(?:ab)*c|(?:ab)*d", ""),
    # Non-capturing groups are spliced into their branch before step 1.
    ("(?:a)b|ab", ""),
    ("(?:ab)c|ad", ""),
    ("(?:ab|ac)d|ae", ""),
    ("(?:a|b)c|[ab]d", ""),
    ("(?:)a|a", ""),
    ("(?:(?:a)b)c|abd", ""),
    # Empty branches stop step 1 and refuse step 2.
    ("|a", ""),
    ("a|", ""),
    ("||", ""),
    ("a||b", ""),
    ("ab|a", ""),
    # Nesting: every group body is rewritten on its own.
    ("(a|b)", ""),
    ("(ab|ac)", ""),
    ("(?:a|b)+", ""),
    (r"^(?:\d|\w)+$", ""),
    ("((a|b)|(c|d))", ""),
    ("(?:(?:a|b)|(?:c|d))", ""),
    ("x(?:ab|ac)y|x(?:ab|ac)z", ""),
    ("a(?:b|c)|a(?:b|d)", ""),
    ("(?P<n>a|b)c|(?P<m>a|b)d", ""),
    ("(?:ab|cd)|(?:ae|cf)", ""),
    # Flags that produce no items: verbose whitespace and comments, flag groups.
    ("a b|a c", "x"),
    ("(?x) a # one\n | a b", ""),
    ("(?s).|.", ""),
    ("(?#c)a|a", ""),
    ("a(?#c)b|ac", ""),
    # Quantifier braces that are not a quantifier are a literal {.
    ("{|a", ""),
    ("a{|a}", ""),
    # Inline global flags change what the items match, not which items they are.
    ("(?m)^a|^b", ""),
    (r"(?a)\d|\w", ""),
]

# Pieces the generated patterns are built from, chosen so that many pairs of branches
# share or almost share a first item.
FUZZ_PIECES = (
    "a", "a", "b", "[a]", "[aa]", "[ab]", "[ba]", "[a-a]", "[^a]", "[^ab]", r"\x61",
    r"\d", r"\w", r"[\d]", ".", "^", r"\A", "$", r"\Z", r"\b",
    "(?:", "(?:", "(", ")", ")", "|", "|", "|", "*", "+", "?",
)


class ShapeAgainstCPythonTests(unittest.TestCase):
    def test_every_case_has_cpythons_shape(self):
        self.assertGreaterEqual(len(SHAPE_CASES), 60)
        for pattern, flags in SHAPE_CASES:
            with self.subTest(pattern=pattern, flags=flags):
                expected, actual = shapes_of(pattern, flags)
                self.assertEqual(actual, expected)


class GeneratedShapeTests(unittest.TestCase):
    def test_generated_patterns_have_cpythons_shape(self):
        generator = random.Random(FUZZ_SEED)
        compared = 0
        for _ in range(fuzz_count(1500)):
            pattern = "".join(
                generator.choice(FUZZ_PIECES) for _ in range(generator.randint(1, 10))
            )
            flags = generator.choice(("", "", "m", "s", "a"))
            try:
                re.compile(pattern, re_flag_bits(flags))
                parse(pattern, flags)
            except (re.error, PatternError):
                continue
            compared += 1
            with self.subTest(pattern=pattern, flags=flags):
                expected, actual = shapes_of(pattern, flags)
                self.assertEqual(actual, expected)
        if fuzz_count(1500) >= 1500:
            self.assertGreater(compared, 300)


class NamedRuleTests(unittest.TestCase):
    """The rules one at a time. Each first checks what CPython does, so a change in
    CPython shows up here rather than as a silent shift in the shape test."""

    def assert_same_branching(self, pattern: str, flags: str = "") -> None:
        expected, actual = shapes_of(pattern, flags)
        self.assertEqual(actual, expected)
        self.assertEqual(sisyphus_has_alt(pattern, flags), cpython_has_branch(pattern, flags))

    def test_digit_or_word_is_one_set(self):
        self.assertFalse(cpython_has_branch(r"\d|\w"))
        self.assert_same_branching(r"\d|\w")

    def test_literal_or_class_is_one_set(self):
        self.assertFalse(cpython_has_branch("a|[bc]"))
        self.assert_same_branching("a|[bc]")

    def test_negated_single_class_is_not_merged(self):
        self.assertTrue(cpython_has_branch("[^a]|b"))
        self.assert_same_branching("[^a]|b")

    def test_negated_class_is_not_merged(self):
        self.assertTrue(cpython_has_branch("[^ab]|c"))
        self.assert_same_branching("[^ab]|c")

    def test_dot_is_not_merged(self):
        self.assertTrue(cpython_has_branch(".|a"))
        self.assert_same_branching(".|a")

    def test_identical_branches_keep_two_empty_options(self):
        # CPython: [(LITERAL, 97), (BRANCH, (None, [[], []]))].
        self.assertTrue(cpython_has_branch("a|a"))
        tree = parse("a|a").tree
        self.assertEqual(
            tree,
            syntax.Cat(
                (
                    syntax.Char(CharSet.single(ord("a"))),
                    syntax.Alt((syntax.Empty(), syntax.Empty())),
                )
            ),
        )

    def test_caret_and_backslash_a_are_different_items(self):
        self.assertTrue(cpython_has_branch(r"^a|\Aa"))
        self.assert_same_branching(r"^a|\Aa")
        self.assertTrue(isinstance(parse(r"^a|\Aa").tree, syntax.Alt))

    def test_one_letter_class_equals_the_letter(self):
        # CPython: [(LITERAL, 97), (LITERAL, 98), (BRANCH, (None, [[], []]))].
        self.assertEqual(_name(cpython_parse("[a]b|ab")[0][0]), "LITERAL")
        self.assert_same_branching("[a]b|ab")
        self.assertIsInstance(parse("[a]b|ab").tree, syntax.Cat)

    def test_one_point_range_is_not_the_letter(self):
        self.assertTrue(cpython_has_branch("[a-a]b|ab"))
        self.assert_same_branching("[a-a]b|ab")
        self.assertIsInstance(parse("[a-a]b|ab").tree, syntax.Alt)

    def test_groups_are_never_factored(self):
        self.assertEqual(_name(cpython_parse("(a)|(a)")[0][0]), "BRANCH")
        self.assert_same_branching("(a)|(a)")
        self.assertIsInstance(parse("(a)|(a)").tree, syntax.Alt)

    def test_repeats_are_never_factored(self):
        self.assertEqual(_name(cpython_parse("a*|a*")[0][0]), "BRANCH")
        self.assert_same_branching("a*|a*")
        self.assertIsInstance(parse("a*|a*").tree, syntax.Alt)

    def test_noncapturing_group_is_spliced_before_factoring(self):
        self.assertEqual(_name(cpython_parse("(?:ab)c|ad")[0][0]), "LITERAL")
        self.assert_same_branching("(?:ab)c|ad")

    def test_merged_set_counts_as_a_set_for_the_outer_alternation(self):
        # (?:a|b) becomes (IN, [a, b]), which equals [ab] in the other branch.
        self.assertEqual(_name(cpython_parse("(?:a|b)c|[ab]d")[0][0]), "IN")
        self.assert_same_branching("(?:a|b)c|[ab]d")

    def test_lookahead_body_is_still_rejected(self):
        with self.assertRaises(UnsupportedFeature):
            parse("(?=a|b)c")


class PositionTests(unittest.TestCase):
    def test_merged_set_spans_the_alternation(self):
        tree = parse("x(?:a|b)y").tree
        merged = tree.items[1].body
        self.assertIsInstance(merged, syntax.Char)
        self.assertEqual((merged.start, merged.end), (4, 7))

    def test_factored_prefix_keeps_its_own_span(self):
        tree = parse("ab|ac").tree
        self.assertEqual((tree.items[0].start, tree.items[0].end), (0, 1))
        rest = tree.items[1]
        self.assertIsInstance(rest, syntax.Char)
        self.assertEqual((rest.start, rest.end), (1, 5))


class RegressionTests(unittest.TestCase):
    def test_regression_digit_or_word_loop_is_not_reported_vulnerable(self):
        # CPython runs ^(?:\d|\w)+$ in linear time: re.DEBUG shows
        # MAX_REPEAT 1 MAXREPEAT / IN CATEGORY_DIGIT CATEGORY_WORD, no BRANCH.
        from sisyphus.verdict import EXPONENTIAL, POLYNOMIAL, decide

        self.assertFalse(sisyphus_has_alt(r"^(?:\d|\w)+$"))
        outcome = decide(r"^(?:\d|\w)+$", "", "search").outcome
        self.assertNotIn(outcome, (EXPONENTIAL, POLYNOMIAL))

    def test_regression_identical_branches_stay_ambiguous(self):
        # Factoring a|a must leave CPython's two empty options, not collapse them:
        # CPython's time on ^(?:a|a)+$ against 'a' * n + '!' roughly doubles per extra
        # 'a' (measured on 3.14: 1.0 ms at 14, 3.6 ms at 16, 12.3 ms at 18).
        self.assertTrue(cpython_has_branch(r"^(?:a|a)+$"))
        self.assertTrue(sisyphus_has_alt(r"^(?:a|a)+$"))


if __name__ == "__main__":
    unittest.main()
