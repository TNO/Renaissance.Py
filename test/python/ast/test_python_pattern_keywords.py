# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for matching the keyword arguments of a class or a call with the `**$$kws` placeholder."""

import pytest
from hamcrest import assert_that, equal_to, has_entries, has_length

from python.ast.backends import captured_code, find_matches, on_both_backends
lazy from python.ast.backends import PythonNodeType

CLASS_PATTERN = "class $c($$bases, **$$kws):\n    $$body"
DECORATED_CLASS_PATTERN = "@$$decorators\nclass $c[$$tps]($$bases, **$$kws):\n    $$body"
CALL_PATTERN = "f($$args, **$$kws)"


@on_both_backends
class TestPatternKeywords:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("pattern", "code", "expected_keywords"),
        [
            pytest.param(CLASS_PATTERN, "class C:\n    pass\n", [], id="class_without_bases"),
            pytest.param(CLASS_PATTERN, "class C(B):\n    pass\n", [], id="class_without_keywords"),
            pytest.param(CLASS_PATTERN, "class C(B, metaclass=M):\n    pass\n", ["metaclass=M"], id="class_one_keyword"),
            pytest.param(CLASS_PATTERN, "class C(metaclass=M):\n    pass\n", ["metaclass=M"], id="class_only_keyword"),
            pytest.param(
                CLASS_PATTERN,
                "class C(B, metaclass=M, flag=True):\n    pass\n",
                ["metaclass=M", "flag=True"],
                id="class_several_keywords",
            ),
            pytest.param(CLASS_PATTERN, "class C(B, **options):\n    pass\n", ["**options"], id="class_unpacked_keywords"),
            pytest.param(
                DECORATED_CLASS_PATTERN,
                "@d\nclass C[T](B, x=1, **options):\n    pass\n",
                ["x=1", "**options"],
                id="decorated_generic_class",
            ),
            pytest.param(CALL_PATTERN, "f()\n", [], id="call_without_arguments"),
            pytest.param(CALL_PATTERN, "f(1)\n", [], id="call_without_keywords"),
            pytest.param(CALL_PATTERN, "f(1, a=2, b=3)\n", ["a=2", "b=3"], id="call_several_keywords"),
            pytest.param(CALL_PATTERN, "f(**options)\n", ["**options"], id="call_unpacked_keywords"),
        ],
    )
    def test_placeholder_captures_every_keyword_argument(
        self, node_type: PythonNodeType, pattern: str, code: str, expected_keywords: list[str]
    ) -> None:
        """Verify `**$$kws` matches the class or call whatever its number of keyword arguments and captures each one."""
        matches = find_matches(node_type, pattern, code)

        assert_that(matches, has_length(1))
        assert_that(captured_code(matches[0])["$$kws"], equal_to(expected_keywords))

    def test_written_base_class_must_be_the_same(self, node_type: PythonNodeType) -> None:
        """Verify a base class written in the pattern, as in `class $c(Base, **$$kws)`, matches only that base."""
        pattern = "class $c(Base, **$$kws):\n    $$body"

        assert_that(find_matches(node_type, pattern, "class C(Base, metaclass=M):\n    pass\n"), has_length(1))
        assert_that(find_matches(node_type, pattern, "class C(Other, metaclass=M):\n    pass\n"), has_length(0))

    @pytest.mark.parametrize(
        ("code", "expected_matches"),
        [
            pytest.param('T = TypeVar("T")\n', 0, id="no_keyword"),
            pytest.param('T = TypeVar("T", bound=A)\n', 1, id="one_keyword"),
            pytest.param('T = TypeVar("T", bound=A, covariant=True)\n', 0, id="two_keywords"),
        ],
    )
    def test_multi_placeholders_for_a_name_and_value_match_one_keyword(
        self, node_type: PythonNodeType, code: str, expected_matches: int
    ) -> None:
        """Verify `$$names=$$values` in a call matches exactly one keyword argument, not any number of them."""
        assert_that(find_matches(node_type, "$t = TypeVar($$args, $$names=$$values)", code), has_length(expected_matches))

    def test_named_keyword_placeholder_still_captures_its_name_and_value(self, node_type: PythonNodeType) -> None:
        """Verify `$kw=$v` keeps matching one keyword argument and binding its name and value."""
        matches = find_matches(node_type, "class $c($$bases, $kw=$v):\n    $$body", "class C(B, metaclass=M):\n    pass\n")

        assert_that(matches, has_length(1))
        assert_that(captured_code(matches[0]), has_entries({"$kw": ["metaclass"], "$v": ["M"]}))
