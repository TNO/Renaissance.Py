# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for matching the PEP 695 type parameters of a function or class with `$` placeholders."""

import pytest
from hamcrest import assert_that, equal_to, has_length

from python.ast.backends import captured_code, find_matches, on_both_backends
lazy from python.ast.backends import PythonNodeType

FUNCTION_PATTERN = "def $f[$$tps]($$args) -> $r:\n    $$body"
DECORATED_FUNCTION_PATTERN = "@$$decorators\ndef $f[$$tps]($$args) -> $r:\n    $$body"
CLASS_PATTERN = "class $c[$$tps]($$bases):\n    $$body"
SINGLE_PATTERN = "def $f[$t]($$args):\n    $$body"
BOUND_PATTERN = "def $f[$t: $b]($$args):\n    $$body"
SELF_TYPE_PATTERN = "def $f[$t]($s: $t) -> $t:\n    $$body"


@on_both_backends
class TestPatternTypeParameters:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("pattern", "code", "expected_count"),
        [
            pytest.param(FUNCTION_PATTERN, "def f(x) -> int:\n    return 1\n", 0, id="function_none"),
            pytest.param(FUNCTION_PATTERN, "def f[_T](x: _T) -> _T:\n    return x\n", 1, id="function_one"),
            pytest.param(FUNCTION_PATTERN, "def f[A, B](a: A, b: B) -> A:\n    return a\n", 2, id="function_two"),
            pytest.param(FUNCTION_PATTERN, "def f[A, B, C](a: A) -> A:\n    return a\n", 3, id="function_three"),
            pytest.param(FUNCTION_PATTERN, "def f[_T: int](x: _T) -> _T:\n    return x\n", 1, id="function_bound"),
            pytest.param(FUNCTION_PATTERN, "def f[**_P](x) -> int:\n    return 1\n", 1, id="function_param_spec"),
            pytest.param(FUNCTION_PATTERN, "def f[*_Ts](x) -> int:\n    return 1\n", 1, id="function_type_var_tuple"),
            pytest.param(FUNCTION_PATTERN, "async def f[A, B](a: A) -> B:\n    return a\n", 2, id="async_function"),
            pytest.param(DECORATED_FUNCTION_PATTERN, "@d\ndef f[A, B](a: A) -> B:\n    return a\n", 2, id="decorated_function"),
            pytest.param(CLASS_PATTERN, "class C:\n    a: int\n", 0, id="class_none"),
            pytest.param(CLASS_PATTERN, "class C[_T]:\n    a: _T\n", 1, id="class_one"),
            pytest.param(CLASS_PATTERN, "class C[A, B]:\n    a: A\n", 2, id="class_two"),
            pytest.param(CLASS_PATTERN, "class C[A, B](Base):\n    a: A\n", 2, id="class_with_base"),
        ],
    )
    def test_placeholder_captures_every_type_parameter(
        self, node_type: PythonNodeType, pattern: str, code: str, expected_count: int
    ) -> None:
        """Verify `[$$tps]` matches the declaration and captures all of its type parameters, whatever their number or kind."""
        matches = find_matches(node_type, pattern, code)

        assert_that(matches, has_length(1))
        assert_that(captured_code(matches[0])["$$tps"], has_length(expected_count))

    @pytest.mark.parametrize(
        ("pattern", "placeholder", "code", "expected_name_and_offset"),
        [
            pytest.param(SINGLE_PATTERN, "$t", "def f[T](x):\n    pass\n", ("T", 6), id="type_var"),
            pytest.param("class $c[$t]:\n    $$body", "$t", "class C[T]:\n    pass\n", ("T", 8), id="class"),
            pytest.param(BOUND_PATTERN, "$t", "def f[T: int](x):\n    pass\n", ("T", 6), id="bound"),
            pytest.param("def $f[**$p]($$args):\n    $$body", "$p", "def f[**P](x):\n    pass\n", ("P", 8), id="param_spec"),
            pytest.param("def $f[*$ts]($$args):\n    $$body", "$ts", "def f[*Ts](x):\n    pass\n", ("Ts", 7), id="type_var_tuple"),
            pytest.param(SINGLE_PATTERN, "$t", "x = 'é'\ndef f[ñ](x):\n    pass\n", ("ñ", 15), id="non_ascii"),
            pytest.param(SINGLE_PATTERN, "$t", "def f[ª](x):\n    pass\n", ("ª", 6), id="normalized_by_python"),
        ],
    )
    def test_placeholder_captures_the_name_as_a_node(
        self, node_type: PythonNodeType, pattern: str, placeholder: str, code: str, expected_name_and_offset: tuple[str, int]
    ) -> None:
        """Verify a placeholder for a type parameter captures a node with the name's source text and byte offset."""
        matches = find_matches(node_type, pattern, code)

        assert_that(matches, has_length(1))
        name = matches[0].expansions[placeholder][0]
        expected_name, expected_offset = expected_name_and_offset
        assert_that(name.signature, equal_to(expected_name))
        assert_that(name.offset, equal_to(expected_offset))

    @pytest.mark.parametrize(
        ("code", "expected_count"),
        [
            pytest.param("def f[T](x):\n    pass\n", 1, id="type_var"),
            pytest.param("def f[T: int](x):\n    pass\n", 0, id="bound"),
            pytest.param("def f[T = int](x):\n    pass\n", 0, id="default"),
            pytest.param("def f[**P](x):\n    pass\n", 0, id="param_spec"),
            pytest.param("def f[*Ts](x):\n    pass\n", 0, id="type_var_tuple"),
        ],
    )
    def test_single_placeholder_matches_a_type_var_without_bound_or_default(
        self, node_type: PythonNodeType, code: str, expected_count: int
    ) -> None:
        """Verify `[$t]` matches only a TypeVar without a bound or a default, as a written name such as `[T]` does."""
        assert_that(find_matches(node_type, SINGLE_PATTERN, code), has_length(expected_count))

    @pytest.mark.parametrize(
        ("pattern", "code", "expected_count"),
        [
            pytest.param(SELF_TYPE_PATTERN, "def f[T](x: T) -> T:\n    return x\n", 1, id="same_name"),
            pytest.param(SELF_TYPE_PATTERN, "def f[T](x: U) -> T:\n    return x\n", 0, id="other_name"),
            pytest.param("class $c[$t]:\n    x: $t", "class C[T]:\n    x: T\n", 1, id="class_same_name"),
            pytest.param("class $c[$t]:\n    x: $t", "class C[T]:\n    x: U\n", 0, id="class_other_name"),
            pytest.param("def $f[$t: $b]($s: $t) -> $t:\n    $$body", "def f[T: int](x: T) -> T:\n    return x\n", 1, id="bound"),
            pytest.param(
                "def $f[**$p]($g: Callable[$p, int]):\n    $$body",
                "def f[**P](g: Callable[P, int]):\n    pass\n",
                1,
                id="param_spec",
            ),
            pytest.param("def $f[*$ts]($x: tuple[*$ts]):\n    $$body", "def f[*Ts](x: tuple[*Ts]):\n    pass\n", 1, id="type_var_tuple"),
        ],
    )
    def test_repeated_placeholder_compares_the_name_with_a_use(
        self, node_type: PythonNodeType, pattern: str, code: str, expected_count: int
    ) -> None:
        """Verify a placeholder repeated in a type parameter and an annotation matches only when both are the same name."""
        assert_that(find_matches(node_type, pattern, code), has_length(expected_count))

    @pytest.mark.parametrize(
        ("code", "expected_count"),
        [
            pytest.param("def f[T](x: T) -> T:\n    return x\n", 1, id="same_name"),
            pytest.param("def f[_T](x: _T) -> _T:\n    return x\n", 0, id="other_name"),
        ],
    )
    def test_written_type_parameter_matches_only_that_name(self, node_type: PythonNodeType, code: str, expected_count: int) -> None:
        """Verify a type parameter written in the pattern matches the same name only."""
        matches = find_matches(node_type, "def $f[T]($$args) -> $r:\n    $$body", code)

        assert_that(matches, has_length(expected_count))
