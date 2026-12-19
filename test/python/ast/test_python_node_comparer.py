# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for comparing PythonRstNode trees with RST_NODE_COMPARER."""

import pytest
from hamcrest import assert_that, equal_to, not_

from node_matchers import structurally_equal_to
from renaissance.integrations.python.ast.rst_node import RST_NODE_COMPARER, PythonRstNode

NAMES_NOT_COMPARED = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="The names of global and nonlocal statements are not in the tree, see #326."
)


def _statement(code: str) -> PythonRstNode:
    """Return the first statement of code, parsed on its own."""
    return PythonRstNode.load_from_text(code).children[0]


class TestRstNodeComparer:
    """Tests for comparing PythonRstNode trees with RST_NODE_COMPARER."""

    def test_equal_statements(self) -> None:
        """Two separately parsed copies of a statement are equal."""
        assert_that(_statement("x + 1"), structurally_equal_to(_statement("x + 1"), RST_NODE_COMPARER))

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param("x + 1", "x + 2", id="other-constant"),
            pytest.param("x + 1", "x - 1", id="other-operator"),
            pytest.param("f(1, 2)", "f(1)", id="extra-argument-in-first"),
            pytest.param("f(1)", "f(1, 2)", id="extra-argument-in-second"),
            pytest.param("break", "continue", id="break-and-continue"),
            pytest.param("yield x", "yield from x", id="yield-and-yield-from"),
            pytest.param("def f(): pass", "async def f(): pass", id="def-and-async-def"),
            pytest.param("global a", "global b", marks=NAMES_NOT_COMPARED, id="other-global-name"),
            pytest.param("global a", "global a, b", marks=NAMES_NOT_COMPARED, id="extra-global-name"),
            pytest.param("nonlocal a", "nonlocal b", marks=NAMES_NOT_COMPARED, id="other-nonlocal-name"),
        ],
    )
    def test_unequal_statements(self, first: str, second: str) -> None:
        """Statements that differ in a constant, an operator, the number of arguments, their kind or a declared name are not equal."""
        assert_that(_statement(first), not_(structurally_equal_to(_statement(second), RST_NODE_COMPARER)))

    def test_index_finds_the_node_itself(self) -> None:
        """Of two statements with the same code, list.index finds the one asked for, not the first that looks alike."""
        module = PythonRstNode.load_from_text("a\na\n")
        second = module.children[1]
        assert_that(module.children.index(second), equal_to(1))
