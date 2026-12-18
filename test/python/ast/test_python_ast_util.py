# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the utility helpers of the Python integration."""

import ast

import pytest
from hamcrest import assert_that, equal_to

from renaissance.integrations.python.ast.util import bound_names


class TestBoundNames:
    """Tests for bound_names."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("x = y", {"x"}, id="assignment"),
            pytest.param("import a", {"a"}, id="import"),
            pytest.param("import a.b", {"a"}, id="import_of_a_submodule"),
            pytest.param("from m import a, b as c", {"a", "c"}, id="from_import_with_an_alias"),
            pytest.param("def f(a, /, b, *c, d, **e): ...", {"f", "a", "b", "c", "d", "e"}, id="function_and_parameters"),
            pytest.param("async def f(): ...", {"f"}, id="async_function"),
            pytest.param("class C[T, *Ts, **P]: ...", {"C", "T", "Ts", "P"}, id="class_and_type_parameters"),
            pytest.param("try: ...\nexcept E as e: ...", {"e"}, id="exception"),
            pytest.param("match x:\n    case [a, *b]: ...\n    case {1: c, **d}: ...", {"a", "b", "c", "d"}, id="match_captures"),
            pytest.param("f(x.a, b=1)", set[str](), id="attribute_and_keyword_argument"),
        ],
    )
    def test_returns_the_names_each_node_binds(self, source: str, expected: set[str]) -> None:
        """The nodes of source together bind the expected names; a name that is only read is left out."""
        names = {name for node in ast.walk(ast.parse(source)) for name in bound_names(node)}

        assert_that(names, equal_to(expected))
