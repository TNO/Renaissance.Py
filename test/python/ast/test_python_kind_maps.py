# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests that each Python parser has its own complete map from node types to semantic kinds."""

import ast
import inspect
lazy from collections.abc import Mapping
lazy from types import ModuleType

import libcst
import pytest
from hamcrest import assert_that, empty

from renaissance.integrations.python.ast.kinds import PYTHON_AST_KIND_MAP, PYTHON_CST_KIND_MAP
from renaissance.syntax_tree.semantic_kind import SemanticKind


def _concrete_subclasses(base: type) -> set[str]:
    """Return the names of every subclass of base that can be instantiated, recursively."""
    names = {subclass.__name__ for subclass in base.__subclasses__() if not inspect.isabstract(subclass)}
    return names.union(*(_concrete_subclasses(subclass) for subclass in base.__subclasses__()))


@pytest.mark.parametrize(
    ("kind_map", "statement_type"),
    [
        pytest.param(PYTHON_AST_KIND_MAP, ast.stmt, id="ast"),
        pytest.param(PYTHON_CST_KIND_MAP, libcst.BaseSmallStatement, id="libcst-small"),
        pytest.param(PYTHON_CST_KIND_MAP, libcst.BaseCompoundStatement, id="libcst-compound"),
    ],
)
def test_every_statement_type_is_classified(kind_map: Mapping[str, SemanticKind], statement_type: type) -> None:
    """Every statement type of a parser has a semantic kind, so a new Python grammar cannot add one unnoticed."""
    classified = {name for name, semantic_kind in kind_map.items() if semantic_kind is not SemanticKind.NODE}
    assert_that(_concrete_subclasses(statement_type) - classified, empty())


@pytest.mark.parametrize(
    ("kind_map", "parser"),
    [
        pytest.param(PYTHON_AST_KIND_MAP, ast, id="ast"),
        pytest.param(PYTHON_CST_KIND_MAP, libcst, id="libcst"),
    ],
)
def test_kind_map_has_only_node_types_of_its_parser(kind_map: Mapping[str, SemanticKind], parser: ModuleType) -> None:
    """The map of a parser has no node type of another parser."""
    assert_that(kind_map.keys() - vars(parser).keys(), empty())
