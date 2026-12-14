# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for matching a function parameter whose name is a placeholder."""

import pytest
from hamcrest import assert_that, equal_to, has_length

from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern

ANNOTATED_PATTERN = "def $f($a: int):\n    $$body"
SELF_TYPE_PATTERN = "def $f($s: $t) -> $t:\n    $$body"


def _find(pattern: str, code: str) -> list[PatternMatch]:
    """Return the matches of pattern in code, parsed with the RST backend."""
    factory = PythonFactory(PythonRstNode)
    root = factory.create_from_text(code, "demo.py")
    return list(match_pattern([root], PythonPatternFactory(factory).create_statements(pattern)))


class TestPatternParameters:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("pattern", "code", "expected_functions"),
        [
            pytest.param(ANNOTATED_PATTERN, "def f(x: int):\n    pass\n", ["f"], id="same_annotation"),
            pytest.param(ANNOTATED_PATTERN, "def f(x: str):\n    pass\n", [], id="other_annotation"),
            pytest.param(ANNOTATED_PATTERN, "def f(x):\n    pass\n", [], id="no_annotation"),
            pytest.param(
                "def $f($a: List[$t]):\n    $$body",
                "def f(a: Dict[str, int]):\n    pass\n\n\ndef g(a: List[int]):\n    pass\n\n\ndef h(b):\n    pass\n",
                ["g"],
                id="placeholder_in_annotation",
            ),
        ],
    )
    def test_annotation_must_match(self, pattern: str, code: str, expected_functions: list[str]) -> None:
        """Verify a parameter with a placeholder name and an annotation matches only a parameter with that annotation."""
        functions = [match.expansions["$f"][0].signature for match in _find(pattern, code)]

        assert_that(functions, equal_to(expected_functions))

    @pytest.mark.parametrize(
        ("pattern", "code", "expected_text", "expected_offset"),
        [
            pytest.param("def $f($a):\n    $$body", "def f(x: int):\n    pass\n", "x: int", 6, id="without_annotation"),
            pytest.param(ANNOTATED_PATTERN, "def f(x: int):\n    pass\n", "x", 6, id="with_annotation"),
            pytest.param(ANNOTATED_PATTERN, "x = 'é'\ndef f(café: int):\n    pass\n", "café", 15, id="non_ascii"),
            pytest.param(ANNOTATED_PATTERN, "def f(ª: int):\n    pass\n", "ª", 6, id="normalized_by_python"),
        ],
    )
    def test_placeholder_captures_the_name_or_the_parameter(
        self, pattern: str, code: str, expected_text: str, expected_offset: int
    ) -> None:
        """Verify `$a` captures the whole parameter, or only its name as a node when the pattern gives an annotation."""
        matches = _find(pattern, code)

        assert_that(matches, has_length(1))
        captured = matches[0].expansions["$a"][0]
        assert_that(captured.signature, equal_to(expected_text))
        assert_that(captured.offset, equal_to(expected_offset))

    @pytest.mark.parametrize(
        ("code", "expected_matches"),
        [
            pytest.param("def f(self: T) -> T:\n    pass\n", 1, id="same_type"),
            pytest.param("def f(self: int) -> T:\n    pass\n", 0, id="other_type"),
        ],
    )
    def test_repeated_placeholder_compares_the_annotation(self, code: str, expected_matches: int) -> None:
        """Verify a placeholder repeated in a parameter's annotation and the return type matches only the same type."""
        assert_that(_find(SELF_TYPE_PATTERN, code), has_length(expected_matches))
