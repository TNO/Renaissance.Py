# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the generated Python type-union AST search strategies."""

import ast
import re

from hypothesis import given
from hypothesis import strategies as st

from test.search_strategies.python_type_and_value import gen_dict, gen_list, gen_tuple, gen_union


@given(gen_union())
def test_gen_union(pair: tuple[ast.expr, st.SearchStrategy[ast.expr]]) -> None:
    """AI: Assert gen_union produces a BinOp/BitOr type expression matching the '|' union syntax."""
    type_expr, _value_gen = pair
    assert isinstance(type_expr, ast.BinOp), f"Unexpected type '{type(type_expr)}', expected ast.BinOp"
    assert isinstance(type_expr.op, ast.BitOr), f"Unexpected operator '{type_expr.op}', expected ast.BitOr"
    s = ast.unparse(type_expr)
    assert re.prefixmatch("^.*\\|.*$", s), f"type '{s}' unexpectedly doesn't match pattern"


@given(gen_list(), st.data())
def test_gen_list(pair: tuple[ast.expr, st.SearchStrategy[ast.expr]], data: st.DataObject) -> None:
    """AI: Assert gen_list produces a list[...] type expression and a matching list-literal value."""
    type_expr, value_gen = pair
    assert isinstance(type_expr, ast.Subscript), f"Unexpected type '{type(type_expr)}', expected ast.Subscript"
    assert isinstance(type_expr.value, ast.Name), f"Unexpected type '{type(type_expr)}', expected ast.Name"
    s = ast.unparse(type_expr)
    assert re.prefixmatch("^list\\[.*\\]$", s), f"type '{s}' unexpectedly doesn't match pattern"
    value_expr = data.draw(value_gen)
    s = ast.unparse(value_expr)
    assert re.prefixmatch("^\\[.*\\]$", s), f"value '{s}' unexpectedly doesn't match pattern"


@given(gen_tuple(), st.data())
def test_gen_tuple(pair: tuple[ast.expr, st.SearchStrategy[ast.expr]], data: st.DataObject) -> None:
    """AI: Assert gen_tuple produces a tuple[...] type expression and a matching tuple-literal value."""
    type_expr, value_gen = pair
    assert isinstance(type_expr, ast.Subscript), f"Unexpected type '{type(type_expr)}', expected ast.Subscript"
    assert isinstance(type_expr.value, ast.Name), f"Unexpected type '{type(type_expr)}', expected ast.Name"
    s = ast.unparse(type_expr)
    assert re.prefixmatch("^tuple\\[.*\\]$", s), f"type '{s}' unexpectedly doesn't match pattern"
    value_expr = data.draw(value_gen)
    s = ast.unparse(value_expr)
    assert re.prefixmatch("^\\(.*\\)$", s), f"value '{s}' unexpectedly doesn't match pattern"


@given(gen_dict(), st.data())
def test_gen_dict(pair: tuple[ast.expr, st.SearchStrategy[ast.expr]], data: st.DataObject) -> None:
    """AI: Assert gen_dict produces a dict[...] type expression and a matching dict-literal value."""
    type_expr, value_gen = pair
    assert isinstance(type_expr, ast.Subscript), f"Unexpected type '{type(type_expr)}', expected ast.Subscript"
    assert isinstance(type_expr.value, ast.Name), f"Unexpected type '{type(type_expr)}', expected ast.Name"
    s = ast.unparse(type_expr)
    assert re.prefixmatch("^dict\\[.*\\]$", s), f"type '{s}' unexpectedly doesn't match pattern"
    value_expr = data.draw(value_gen)
    s = ast.unparse(value_expr)
    assert re.prefixmatch("^{.*}$", s), f"value '{s}' unexpectedly doesn't match pattern"
