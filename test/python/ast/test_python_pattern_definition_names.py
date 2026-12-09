# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for matching the name of a function or class definition with a placeholder."""

import pytest
from hamcrest import assert_that, equal_to, has_length

from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern

FUNCTION_PATTERN = "def $f():\n    $$body"
SELF_RETURNING_METHOD_PATTERN = "class $c:\n    def $f(self) -> $c:\n        return self"


def _find(pattern: str, code: str) -> list[PatternMatch]:
    """Return the matches of pattern in code, parsed with the RST backend."""
    factory = PythonFactory(PythonRstNode)
    root = factory.create_from_text(code, "demo.py")
    return list(match_pattern([root], PythonPatternFactory(factory).create_statements(pattern)))


class TestPatternDefinitionNames:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("pattern", "placeholder", "code", "expected_name", "expected_offset"),
        [
            pytest.param(FUNCTION_PATTERN, "$f", "def f():\n    pass\n", "f", 4, id="function"),
            pytest.param("async def $f():\n    $$body", "$f", "async def f():\n    pass\n", "f", 10, id="async_function"),
            pytest.param("class $c:\n    $$body", "$c", "class C:\n    pass\n", "C", 6, id="class"),
            pytest.param("@dec\ndef $f():\n    $$body", "$f", "@dec\ndef f():\n    pass\n", "f", 9, id="decorated"),
            pytest.param(FUNCTION_PATTERN, "$f", "x = 'é'\ndef  café():\n    pass\n", "café", 14, id="non_ascii"),
            pytest.param("class $c:\n    $$body", "$c", "class ª:\n    pass\n", "ª", 6, id="normalized_by_python"),
        ],
    )
    def test_placeholder_captures_the_name_as_a_node(
        self, pattern: str, placeholder: str, code: str, expected_name: str, expected_offset: int
    ) -> None:
        """Verify a placeholder in a definition's name captures a node with the name's source text and byte offset."""
        matches = _find(pattern, code)

        assert_that(matches, has_length(1))
        name = matches[0].expansions[placeholder][0]
        assert_that(name.signature, equal_to(expected_name))
        assert_that(name.offset, equal_to(expected_offset))

    @pytest.mark.parametrize(
        ("code", "expected_matches"),
        [
            pytest.param("class Shape:\n    def scale(self) -> Shape:\n        return self\n", 1, id="same_name"),
            pytest.param("class Other:\n    def scale(self) -> Shape:\n        return self\n", 0, id="other_name"),
        ],
    )
    def test_repeated_placeholder_compares_the_name_with_a_use(self, code: str, expected_matches: int) -> None:
        """Verify a placeholder repeated in a class name and an annotation matches only when both are the same name."""
        assert_that(_find(SELF_RETURNING_METHOD_PATTERN, code), has_length(expected_matches))
