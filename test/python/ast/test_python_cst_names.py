# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the variables in a PythonCstNode, and for the expression in a string."""

import pytest
from hamcrest import assert_that, equal_to, none

from renaissance.integrations.python.ast.cst_names import expression_in_string, names_used, variables
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.utils.ast_utils import traverse


def _first_string(code: str) -> PythonCstNode:
    """Return the first string in code."""
    return next(node for node in traverse(PythonCstNode.load_from_text(code)) if node.parser_kind.endswith("String"))


class TestVariables:
    """Tests for variables."""

    @pytest.mark.parametrize(
        ("code", "expected"),
        [
            pytest.param("a = b", ["a", "b"], id="assignment"),
            pytest.param("def f[T](a: T): ...", ["f", "T", "a", "T"], id="definition"),
            pytest.param("def f():\n    global a", ["f", "a"], id="global"),
            pytest.param("a.b.c", ["a"], id="attribute"),
            pytest.param("f(a, b=c)", ["f", "a", "c"], id="keyword-argument"),
            pytest.param("import a", ["a"], id="import"),
            pytest.param("import a.b", ["a"], id="import-of-a-submodule"),
            pytest.param("import a.b as c", ["c"], id="import-as"),
            pytest.param("from a.b import c, d as e", ["c", "e"], id="from-import"),
            pytest.param("match a:\n    case B(c=d): ...", ["a", "B", "d"], id="keyword-pattern"),
        ],
    )
    def test_labels_are_no_variables(self, code: str, expected: list[str]) -> None:
        """An attribute, a keyword, and the module and original name of an import are left out."""
        assert_that([name.name for name in variables(PythonCstNode.load_from_text(code))], equal_to(expected))


class TestNamesUsed:
    """Tests for names_used."""

    @pytest.mark.parametrize(
        ("code", "expected"),
        [
            pytest.param("a.b", {"a"}, id="variable"),
            pytest.param("a: 'b'", {"a", "b"}, id="string"),
            pytest.param("a: \"list['b']\"", {"a", "list", "b"}, id="string-in-a-string"),
            pytest.param("a = 'two words'", {"a"}, id="text"),
        ],
    )
    def test_includes_the_names_in_strings(self, code: str, expected: set[str]) -> None:
        """The names are those of the variables, and of those in a string that holds an expression."""
        assert_that(names_used(PythonCstNode.load_from_text(code)), equal_to(expected))


class TestExpressionInString:
    """Tests for expression_in_string."""

    @pytest.mark.parametrize(
        ("code", "expected"),
        [
            pytest.param("'list[a]'", ["list", "a"], id="plain"),
            pytest.param("'list[' 'a]'", ["list", "a"], id="concatenated"),
            pytest.param("'a  # comment'", ["a"], id="comment"),
            pytest.param("'*a'", ["a"], id="unpacked"),
            pytest.param("'''\n    a\n'''", ["a"], id="space-around-it"),
        ],
    )
    def test_returns_the_expression(self, code: str, expected: list[str]) -> None:
        """The variables of the expression are those that the value of the string has."""
        expression = expression_in_string(_first_string(code))
        assert_that([name.name for name in variables(expression)] if expression else None, equal_to(expected))

    @pytest.mark.parametrize("code", ["'two words'", "'a) + (b'", "'a] + [b'", "''", "b'a'", "f'a'", "'\\ud800'", "'\\ufeffa'"])
    def test_returns_none_without_an_expression(self, code: str) -> None:
        """A string that holds something else, a bytes literal and an f-string have no expression."""
        assert_that(expression_in_string(_first_string(code)), none())
