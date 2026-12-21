# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for matching a function parameter whose name is a placeholder."""

import pytest
from hamcrest import assert_that, equal_to, has_length

from python.ast.backends import captured_code, find_matches, on_both_backends
lazy from python.ast.backends import PythonNodeType

ANNOTATED_PATTERN = "def $f($a: int):\n    $$body"
SELF_TYPE_PATTERN = "def $f($s: $t) -> $t:\n    $$body"
EVERY_KIND_PATTERN = "def $f($$positional_only, /, $$params=$$defaults, *$$varargs, $$keyword_only=$$keyword_defaults, **$$kwargs): pass"
ONE_LIST_PATTERN = "def f($$args): pass"


@on_both_backends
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
    def test_annotation_must_match(self, node_type: PythonNodeType, pattern: str, code: str, expected_functions: list[str]) -> None:
        """Verify a parameter with a placeholder name and an annotation matches only a parameter with that annotation."""
        functions = [captured_code(match)["$f"] for match in find_matches(node_type, pattern, code)]

        assert_that(functions, equal_to([[name] for name in expected_functions]))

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
        self, node_type: PythonNodeType, pattern: str, code: str, expected_text: str, expected_offset: int
    ) -> None:
        """Verify `$a` captures the whole parameter, or only its name as a node when the pattern gives an annotation."""
        matches = find_matches(node_type, pattern, code)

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
    def test_repeated_placeholder_compares_the_annotation(self, node_type: PythonNodeType, code: str, expected_matches: int) -> None:
        """Verify a placeholder repeated in a parameter's annotation and the return type matches only the same type."""
        assert_that(find_matches(node_type, SELF_TYPE_PATTERN, code), has_length(expected_matches))

    @pytest.mark.parametrize(
        ("code", "expected_captures"),
        [
            pytest.param("def f(): pass\n", {}, id="no_parameters"),
            pytest.param("def f(a): pass\n", {"$$params": ["a"]}, id="positional_or_keyword"),
            pytest.param("def f(a, b=1): pass\n", {"$$params": ["a", "b"], "$$defaults": ["1"]}, id="default"),
            pytest.param("def f(a: int = 1): pass\n", {"$$params": ["a: int"], "$$defaults": ["1"]}, id="annotation_and_default"),
            pytest.param("def f(a, /): pass\n", {"$$positional_only": ["a"]}, id="positional_only"),
            pytest.param("def f(*a): pass\n", {"$$varargs": ["a"]}, id="var_positional"),
            pytest.param("def f(*, a): pass\n", {"$$keyword_only": ["a"]}, id="keyword_only"),
            pytest.param("def f(*, a=1): pass\n", {"$$keyword_only": ["a"], "$$keyword_defaults": ["1"]}, id="keyword_only_default"),
            pytest.param("def f(**a): pass\n", {"$$kwargs": ["a"]}, id="var_keyword"),
            pytest.param(
                "def f(a, /, b, c=1, *d, e, g=2, **h): pass\n",
                {
                    "$$positional_only": ["a"],
                    "$$params": ["b", "c"],
                    "$$defaults": ["1"],
                    "$$varargs": ["d"],
                    "$$keyword_only": ["e", "g"],
                    "$$keyword_defaults": ["2"],
                    "$$kwargs": ["h"],
                },
                id="every_kind",
            ),
        ],
    )
    def test_placeholder_for_each_kind_matches_every_function(
        self, node_type: PythonNodeType, code: str, expected_captures: dict[str, list[str]]
    ) -> None:
        """Verify a pattern with a placeholder for each kind of parameter matches any function and captures its parameters by kind."""
        matches = find_matches(node_type, EVERY_KIND_PATTERN, code)

        assert_that(matches, has_length(1))
        captures = {name: captured for name, captured in captured_code(matches[0]).items() if captured}
        assert_that(captures, equal_to({"$f": ["f"]} | expected_captures))

    @pytest.mark.parametrize(
        ("code", "expected_matches"),
        [
            pytest.param("def f(): pass\n", 1, id="no_parameters"),
            pytest.param("def f(a, b: int): pass\n", 1, id="positional_or_keyword"),
            pytest.param("def f(a, b=1): pass\n", 0, id="default"),
            pytest.param("def f(a, /): pass\n", 0, id="positional_only"),
            pytest.param("def f(*a): pass\n", 0, id="var_positional"),
            pytest.param("def f(*, a): pass\n", 0, id="keyword_only"),
            pytest.param("def f(**a): pass\n", 0, id="var_keyword"),
        ],
    )
    def test_one_placeholder_matches_only_parameters_of_its_kind(self, node_type: PythonNodeType, code: str, expected_matches: int) -> None:
        """Verify `$$args` alone matches only positional-or-keyword parameters without a default value."""
        assert_that(find_matches(node_type, ONE_LIST_PATTERN, code), has_length(expected_matches))
