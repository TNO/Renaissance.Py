# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for comparing the trees of both Python backends with their NodeComparer."""

import pytest
from hamcrest import assert_that, equal_to, not_

from node_matchers import structurally_equal_to
from renaissance.integrations.python.ast.cst_groups import CST_NODE_COMPARER
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.rst_node import RST_NODE_COMPARER, PythonRstNode
lazy from renaissance.syntax_tree.node_comparer import NodeComparer

NAMES_NOT_COMPARED = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="The names of global, nonlocal and keyword class patterns are not in the tree, see #326."
)

type PythonNodeType = type[PythonRstNode | PythonCstNode]

BACKENDS = [
    pytest.param(PythonRstNode, RST_NODE_COMPARER, id="rst"),
    pytest.param(PythonCstNode, CST_NODE_COMPARER, id="cst"),
]


def _statement(node_type: PythonNodeType, code: str) -> PythonRstNode | PythonCstNode:
    """Return the first statement of code, parsed on its own."""
    module = node_type.load_from_text(code)
    return next(child for child in module.children if child.is_statement)


@pytest.mark.parametrize(("node_type", "comparer"), BACKENDS)
class TestPythonNodeComparer:
    """Tests for comparing the trees of both Python backends with their NodeComparer."""

    def test_equal_statements(self, node_type: PythonNodeType, comparer: NodeComparer) -> None:
        """Two separately parsed copies of a statement are equal."""
        assert_that(_statement(node_type, "x + 1"), structurally_equal_to(_statement(node_type, "x + 1"), comparer))

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param("'a'\n", '"a"\n', id="quotes"),
            pytest.param("f(a,b)\n", "f( a , b )\n", id="spaces"),
            pytest.param("f(a)\n", "f(a)  # c\n", id="comment-after-code"),
            pytest.param("f(a)\n", "# c\nf(a)\n", id="comment-line"),
            pytest.param("x + 1\n", "(x + 1)\n", id="parentheses"),
            pytest.param("f(a)\n", "f(a,)\n", id="trailing-comma"),
            pytest.param("f(a, b)\n", "f(a,\n  b)\n", id="line-break-in-brackets"),
            pytest.param("a\nb\n", "a\n\nb\n", id="blank-line"),
            pytest.param("x[1:2]\n", "x[1:2:]\n", id="slice-without-step"),
            pytest.param("a = 1\nb = 2\n", "a = 1; b = 2\n", id="semicolon"),
            pytest.param("if x:\n    pass\n", "if x: pass\n", id="one-line-body"),
            pytest.param("f'{x+1}'\n", "f'{ x + 1 }'\n", id="spaces-in-f-string"),
        ],
    )
    def test_code_in_another_layout_is_equal(self, node_type: PythonNodeType, comparer: NodeComparer, first: str, second: str) -> None:
        """Code that differs only in whitespace, comments, quotes, punctuation or line breaks is equal."""
        assert_that(node_type.load_from_text(first), structurally_equal_to(node_type.load_from_text(second), comparer))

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
            pytest.param("x[1:]", "x[:1]", id="slice-bounds"),
            pytest.param("x[a,]", "x[a]", id="tuple-index"),
            pytest.param("from .m import a", "from ..m import a", id="relative-import-level"),
            pytest.param("def f(a, b): pass", "def f(a, *, b): pass", id="keyword-only-parameter"),
            pytest.param("def f(a, b): pass", "def f(a, /, b): pass", id="positional-only-parameter"),
            pytest.param("f'{x+1=}'", "f'{x + 1=}'", id="spaces-in-debug-expression"),
            pytest.param("f'{x=}'", "f'{x = }'", id="spaces-around-debug-equals-sign"),
            pytest.param("f'{x=}'", "f'{(x)=}'", id="parentheses-in-debug-expression"),
            pytest.param("t'{x+1}'", "t'{x + 1}'", id="spaces-in-t-string"),
        ],
    )
    def test_unequal_statements(self, node_type: PythonNodeType, comparer: NodeComparer, first: str, second: str) -> None:
        """Statements that differ in more than layout, such as a value, the place of a child or the text in a string, are not equal."""
        assert_that(_statement(node_type, first), not_(structurally_equal_to(_statement(node_type, second), comparer)))


@pytest.mark.parametrize(
    ("node_type", "comparer"),
    [
        pytest.param(PythonRstNode, RST_NODE_COMPARER, marks=NAMES_NOT_COMPARED, id="rst"),
        pytest.param(PythonCstNode, CST_NODE_COMPARER, id="cst"),
    ],
)
@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param("global a", "global b", id="other-global-name"),
        pytest.param("global a", "global a, b", id="extra-global-name"),
        pytest.param("nonlocal a", "nonlocal b", id="other-nonlocal-name"),
        pytest.param("match p:\n    case P(x=0): pass", "match p:\n    case P(y=0): pass", id="other-keyword-in-class-pattern"),
    ],
)
def test_statements_with_other_names_are_unequal(node_type: PythonNodeType, comparer: NodeComparer, first: str, second: str) -> None:
    """A global or nonlocal statement, or a class pattern with keywords, that has other names is not equal."""
    assert_that(_statement(node_type, first), not_(structurally_equal_to(_statement(node_type, second), comparer)))


def test_a_default_belongs_to_its_parameter() -> None:
    """Two functions with the same parameters and the same default, but of another parameter, are not equal."""
    first, second = (_statement(PythonCstNode, code) for code in ("def f(*, a=1, b): pass", "def f(*, a, b=1): pass"))
    assert_that(first, not_(structurally_equal_to(second, CST_NODE_COMPARER)))


def test_index_finds_the_node_itself() -> None:
    """Of two statements with the same code, list.index finds the one asked for, not the first that looks alike."""
    module = PythonRstNode.load_from_text("a\na\n")
    second = module.children[1]
    assert_that(module.children.index(second), equal_to(1))
