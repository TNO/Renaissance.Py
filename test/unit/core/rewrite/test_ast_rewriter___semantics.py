# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Property-based tests for rewrite semantics.

Audience: developers and testers.

These tests use Hypothesis to verify that the rewrite-semantics rules hold
universally, complementing the representative BDD examples in:
  test/features/rewrite_semantics.feature

Each test references the BDD scenario it universally covers and the concept
rule it enforces (CONCEPT-REWRITE-SEMANTICS).
"""

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from renaissance.core.match import match_pattern
from renaissance.core.rewrite import ASTRewriter
from renaissance.parser_bindings.python.ast import PythonRstNode
from renaissance.parser_bindings.python.ast.factory import PythonFactory, PythonPatternFactory

# ── Strategies ────────────────────────────────────────────────────────────────

_SIMPLE_ASSIGNMENTS = st.sampled_from(
    [
        "a = 1",
        "b = 2",
        "x = 'hello'",
        "result = True",
        "n = 0",
    ],
)

_REPLACEMENT_TEXTS = st.one_of(
    st.sampled_from(["A", "B", "a = 99", "z = z", "pass", ""]),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz_", min_size=1, max_size=8),
)


# ── Helpers ───────────────────────────────────────────────────────────────────


def _parse_and_find(source: str):
    factory = PythonFactory(PythonRstNode)
    atu = factory.create_from_text(source + "\n", "test.py")
    pattern_factory = PythonPatternFactory(factory)
    pattern = pattern_factory.create_statements(source)
    matches = match_pattern(atu.children, pattern)
    return factory, atu, matches


# ── Property tests ────────────────────────────────────────────────────────────


@settings(max_examples=50)
@given(source=_SIMPLE_ASSIGNMENTS, first=_REPLACEMENT_TEXTS, second=_REPLACEMENT_TEXTS)
def test_replacing_same_node_twice_always_errors(
    source: str,
    first: str,
    second: str,
) -> None:
    """Property: replacing the same AST node twice always raises.

    This holds regardless of the replacement texts, and regardless of whether they are equal.

    BDD counterpart : Scenario 0 in test/features/rewrite_semantics.feature
                      ("Replacements of the same node produce an error")
    Rule source     : CONCEPT-REWRITE-SEMANTICS
                      docs/user/concepts/rewrite_semantics.md
    """
    _, atu, matches = _parse_and_find(source)
    assume(len(matches) > 0)
    node = matches[0].nodes[0]

    rewriter = ASTRewriter(atu)
    rewriter.replace(first, [node])
    rewriter.replace(second, [node])

    with pytest.raises(
        Exception,
        match=(
            r"Conflicting rewrites queued for overlapping source ranges "
            r"\(\d+-\d+ and \d+-\d+\) "
            r"in the same file - applying both would corrupt the output\."
        ),
    ):
        rewriter.apply_to_string()
