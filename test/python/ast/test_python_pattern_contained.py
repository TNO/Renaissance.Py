# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for finding a match inside another match with `contained=True`."""

lazy from collections.abc import Callable, Sequence

import pytest
from hamcrest import assert_that, equal_to

from python.ast.backends import on_both_backends
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.syntax_tree.match_finder import MatchFinder, PatternMatch, find_all, match_pattern
lazy from python.ast.backends import PythonNodeType

FUNCTION_PATTERN = "def $f($$args):\n    $$body"
NESTED_FUNCTION = "def outer():\n    def inner():\n        pass\n    return inner\n"
NESTED_IN_METHOD = "class C:\n    def get(self):\n        def inner():\n            pass\n"


def _found_names(
    node_type: PythonNodeType, code: str, finder: Callable[..., Sequence[PatternMatch]] = match_pattern, **options: bool
) -> list[str]:
    """Return the name of each function that FUNCTION_PATTERN matches in code, in the order finder returns them."""
    factory = PythonFactory(node_type)
    root = factory.create_from_text(code, "demo.py")
    pattern = PythonPatternFactory(factory).create_statements(FUNCTION_PATTERN)
    return [match.expansions["$f"][0].signature for match in finder([root], pattern, **options)]


@on_both_backends
class TestPatternContained:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("code", "expected_names"),
        [
            pytest.param(NESTED_FUNCTION, ["outer"], id="nested"),
            pytest.param(NESTED_IN_METHOD, ["get"], id="inside_a_method"),
        ],
    )
    def test_default_skips_a_match_inside_a_match(self, node_type: PythonNodeType, code: str, expected_names: list[str]) -> None:
        """Verify that by default the nodes of a match are not searched, so a function inside a matched function is not found."""
        assert_that(_found_names(node_type, code), equal_to(expected_names))

    @pytest.mark.parametrize(
        ("code", "expected_names"),
        [
            pytest.param(NESTED_FUNCTION, ["outer", "inner"], id="nested"),
            pytest.param(
                "def outer():\n    def first():\n        pass\n    def second():\n        pass\n",
                ["outer", "first", "second"],
                id="two_nested",
            ),
            pytest.param(
                "def outer():\n    def middle():\n        def inner():\n            pass\n",
                ["outer", "middle", "inner"],
                id="three_levels",
            ),
            pytest.param(
                NESTED_IN_METHOD,
                ["get", "inner"],
                id="inside_a_method",
            ),
            pytest.param(f"{NESTED_FUNCTION}def after():\n    pass\n", ["outer", "inner", "after"], id="before_the_next_statement"),
        ],
    )
    def test_contained_finds_a_match_inside_a_match(self, node_type: PythonNodeType, code: str, expected_names: list[str]) -> None:
        """Verify that with contained=True each match inside a match is found, after the match that contains it."""
        assert_that(_found_names(node_type, code, contained=True), equal_to(expected_names))

    @pytest.mark.parametrize(
        "finder",
        [
            pytest.param(find_all, id="find_all"),
            pytest.param(MatchFinder.find_all, id="MatchFinder.find_all"),
            pytest.param(MatchFinder.match_pattern, id="MatchFinder.match_pattern"),
        ],
    )
    def test_other_entry_points_pass_contained_on(self, node_type: PythonNodeType, finder: Callable[..., Sequence[PatternMatch]]) -> None:
        """Verify that the other entry points also find a match inside a match with contained=True."""
        assert_that(_found_names(node_type, NESTED_FUNCTION, finder, contained=True), equal_to(["outer", "inner"]))
