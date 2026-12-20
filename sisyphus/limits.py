"""Every work bound in Sisyphus, as one named constant each.

Invariant: no loop over input-sized work runs without one of these bounds, and none of
them is a time limit, so the same input reaches the same outcome on a fast and a slow
machine. Values come from docs/02-product-spec.md section 9; change them there first.

``LIMIT_NAMES`` gives the words used in ``too large`` messages, so the message and the
constant cannot drift apart.
"""

from __future__ import annotations

# Checked before parsing starts, so a huge pattern costs nothing but its length.
MAX_PATTERN_LENGTH = 10_000

# The parser uses an explicit stack, but later tree walks still need a bound on depth.
MAX_NESTING_DEPTH = 200

# Bounds matcher and analysis memory. Counted repeats are not unrolled in the exact
# program, so it is reached by long patterns, such as thousands of `a?`, not by
# `a{1000000}`. The analysis program writes counted repeats out as copies, up to
# MAX_COUNTED_COPIES, so a long body inside a counted repeat can reach it there.
MAX_PROGRAM_SIZE = 20_000

# Counted repeats beyond this many copies are widened rather than unrolled
# (docs/05-architecture.md section 6.3).
MAX_COUNTED_COPIES = 64

# 4,000 states keep the pair product at 16 million entries in the worst case.
MAX_AUTOMATON_STATES = 4_000

# Bounds the search for the exponential ambiguity criterion.
MAX_PAIR_NODES = 2_000_000

# Bounds the search for the polynomial ambiguity criterion.
MAX_TRIPLE_NODES = 2_000_000

# The node limits above bound how many product nodes are visited, not the work at each
# one, which grows with the transitions of the states involved. This bounds that work:
# one step per combination of transitions tried, and one per check of what a node's
# states read, in either product search.
MAX_PRODUCT_STEPS = 2_000_000

# Building T considers every path end of a state's epsilon walk, for every state that
# shares the walk: one check each. Also bounds the transitions later passes walk.
MAX_TRANSITION_CHECKS = 500_000

# Intersections and unions walk the intervals of both sets, and a Unicode class has
# hundreds. One unit per operand interval, per automaton built and per ambiguity test.
MAX_CHARSET_WORK = 5_000_000

# Not an outcome: remembered intersections stop here, to bound memory. Results past it
# are worked out, and charged, every time.
MAX_CACHED_INTERVALS = 500_000

# Bounds one run of the reference matcher on one candidate attack string.
MAX_STEPS_PER_RUN = 500_000

# Bounds all measurement for one pattern: a few seconds of pure Python at worst.
MAX_TOTAL_STEPS = 5_000_000

# Nested empty alternatives can multiply epsilon paths; this stops the blow-up.
MAX_EPSILON_PATHS = 2_000

# The path limit above does not bound how long each path is. This bounds the
# instructions the epsilon walks dispatch while one automaton is built, plus one per
# loop a path carries after an instruction that changes them, since that copies them.
MAX_EPSILON_STEPS = 1_000_000

# Bounds how many candidate attack strings are measured.
MAX_CANDIDATES = 20

# Bounds the characters the witness and path searches try at each step: one per atom.
MAX_ALPHABET_ATOMS = 256

# Bounds the path-count search behind LINEAR and the prefix, pump and suffix searches.
MAX_SET_SEARCH_STEPS = 5_000_000

# A finitely ambiguous pattern with more paths than this on one string is not called
# LINEAR: its constant is too large to be a useful proof (open question T7).
MAX_LINEAR_PATHS = 100

# Measurement series stop before building a longer attack string.
MAX_ATTACK_LENGTH = 500_000

# Larger files are reported and skipped by `scan`, not read into memory.
MAX_SCAN_FILE_BYTES = 5 * 1024 * 1024

# `scan` stops walking after this many Python files and says so.
MAX_SCAN_FILES = 100_000

LIMIT_NAMES = {
    "MAX_PATTERN_LENGTH": "pattern length",
    "MAX_NESTING_DEPTH": "nesting depth",
    "MAX_PROGRAM_SIZE": "program size",
    "MAX_COUNTED_COPIES": "counted repeat copies",
    "MAX_AUTOMATON_STATES": "automaton states",
    "MAX_PAIR_NODES": "pair-product nodes",
    "MAX_TRIPLE_NODES": "triple-product nodes",
    "MAX_PRODUCT_STEPS": "product search steps",
    "MAX_TRANSITION_CHECKS": "automaton transition checks",
    "MAX_CHARSET_WORK": "character set work",
    "MAX_CACHED_INTERVALS": "cached set intervals",
    "MAX_STEPS_PER_RUN": "steps per run",
    "MAX_TOTAL_STEPS": "total steps",
    "MAX_EPSILON_PATHS": "epsilon paths",
    "MAX_EPSILON_STEPS": "epsilon walk steps",
    "MAX_CANDIDATES": "candidates",
    "MAX_ALPHABET_ATOMS": "alphabet atoms",
    "MAX_SET_SEARCH_STEPS": "state set search steps",
    "MAX_LINEAR_PATHS": "paths on one string",
    "MAX_ATTACK_LENGTH": "attack string length",
    "MAX_SCAN_FILE_BYTES": "scan file size",
    "MAX_SCAN_FILES": "scanned files",
}
