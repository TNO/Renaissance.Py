# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for renaissance.utils.cst_utils."""

from typing import cast

import libcst as cst
import pytest
from hamcrest import assert_that, equal_to, same_instance

from renaissance.utils.cst_utils import module_statements, names_read_by, runtime_module_names, trailing_of_sole_statement


class TestModuleStatements:
    """Tests for module_statements."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("a = 1\nb = 2\n", ["Assign", "Assign"], id="one-per-line"),
            pytest.param("a = 1; b = 2\n", ["Assign", "Assign"], id="one-per-small-statement"),
            pytest.param("a = 1\nif a:\n    b = 2\n", ["Assign", "If"], id="compound-statement-is-one-item"),
        ],
    )
    def test_yields_the_top_level_statements_in_order(self, source: str, expected: list[str]) -> None:
        """Verify a line of several small statements gives one item each and a compound statement gives one in all."""
        statements = [type(statement).__name__ for statement in module_statements(cst.parse_module(source))]

        assert_that(statements, equal_to(expected))


class TestNamesReadBy:
    """Tests for names_read_by."""

    @pytest.mark.parametrize(
        ("expression", "expected"),
        [
            pytest.param("x", {"x"}, id="name"),
            pytest.param("f(a, key=b)", {"f", "a", "b"}, id="keyword-argument-name-is-not-a-read"),
            pytest.param("np.integer", {"np"}, id="attribute-name-is-not-a-read"),
            pytest.param("a.b.c(d)", {"a", "d"}, id="attribute-chain-reads-only-its-root"),
            pytest.param("int | str", {"int", "str"}, id="built-ins-are-included"),
        ],
    )
    def test_returns_the_names_an_expression_reads(self, expression: str, expected: set[str]) -> None:
        """Verify every name read is returned, but neither an attribute's own name nor a keyword argument's name."""
        assert_that(names_read_by(cst.parse_expression(expression)), equal_to(expected))


class TestRuntimeModuleNames:
    """Tests for runtime_module_names."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("from geometry import Shape\n", {"Shape"}, id="from-import"),
            pytest.param("from geometry import Shape as Form\n", {"Form"}, id="from-import-alias"),
            pytest.param("import os.path\n", {"os"}, id="dotted-import-binds-its-root"),
            pytest.param("import numpy as np\n", {"np"}, id="import-alias"),
            pytest.param("class Shape: ...\ndef area(): ...\n", {"Shape", "area"}, id="class-and-function"),
            pytest.param("Number = int\nSize: type = int\n", {"Number", "Size"}, id="assignments"),
            pytest.param("A, B = 1, 2\n", {"A", "B"}, id="tuple-target"),
            pytest.param("if TYPE_CHECKING:\n    from geometry import Shape\n", set[str](), id="type-checking-block-is-left-out"),
            pytest.param("def f():\n    Shape = 1\n", {"f"}, id="function-body-is-left-out"),
        ],
    )
    def test_returns_the_names_the_top_level_statements_bind(self, source: str, expected: set[str]) -> None:
        """Verify a name bound by a top-level statement is returned, and one bound inside a block is not."""
        assert_that(runtime_module_names(cst.parse_module(source)), equal_to(expected))


class TestTrailingOfSoleStatement:
    """Tests for trailing_of_sole_statement."""

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("x = 1  # note\n", id="with-comment"),
            pytest.param("x = 1\n", id="without-comment"),
        ],
    )
    def test_returns_the_trailing_whitespace_of_a_sole_statement(self, source: str) -> None:
        """Verify the trailing whitespace of the statement's own line is returned."""
        module = cst.parse_module(source)
        line = cast("cst.SimpleStatementLine", module.body[0])

        assert_that(trailing_of_sole_statement(module, line.body[0]), same_instance(line.trailing_whitespace))

    def test_returns_none_when_the_line_holds_other_statements(self) -> None:
        """Verify None is returned for a statement that shares its line with another one."""
        module = cst.parse_module("a = 1; b = 2  # note\n")
        line = cast("cst.SimpleStatementLine", module.body[0])

        assert_that(trailing_of_sole_statement(module, line.body[0]), equal_to(None))
