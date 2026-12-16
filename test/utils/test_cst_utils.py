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

from renaissance.utils.cst_utils import module_statements, trailing_of_sole_statement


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
