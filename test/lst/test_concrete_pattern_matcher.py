# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for concrete (LST-level) pattern matching against tree-sitter-parsed C++ code."""

import pytest
import tree_sitter_cpp
from hamcrest import assert_that, empty, has_length

from renaissance.integrations.tree_sitter.adapter import TreeSitterAdapter
from renaissance.integrations.tree_sitter.extractor import Extractor
from renaissance.integrations.tree_sitter.factory import TreeSitterPatternFactory
lazy from renaissance.syntax_tree import PatternMatch


def find(code: str, pattern: str) -> list[PatternMatch]:
    """Return the matches of pattern in code, both parsed as C++ with tree-sitter."""
    factory = TreeSitterPatternFactory(TreeSitterAdapter(tree_sitter_cpp))
    return Extractor(factory, [pattern]).run(code)


@pytest.mark.parametrize(
    ("code", "pattern"),
    [
        ("a = b;", "$lhs = $rhs;"),
        ("!x;", "!$expr;"),
        ("x && y;", "$left && $right;"),
        ("x ? y : z;", "$cond ? $t : $f;"),
        ("f(x);", "$func($arg);"),
        ("return x;", "return $value;"),
        ("while (x) {}", "while ($cond) {}"),
        ("if (x) { f(x); }", "if ($cond) { $body; }"),
        ("try {} catch (...) {}", "try {} catch (...) {}"),
        ("int f() { return 0; }", "int $f() { return 0; }"),
    ],
)
def test_cpp_pattern(code: str, pattern: str) -> None:
    """Assert a C++ pattern, with or without placeholders, matches its code once."""
    assert_that(find(code, pattern), has_length(1))


@pytest.mark.parametrize(
    ("code", "pattern"),
    [
        ("a = b;", "a == b;"),
        pytest.param(
            "int f() { return 0; }",
            "int g() { return 0; }",
            marks=pytest.mark.xfail(
                reason="Identifiers are not compared, see https://github.com/TNO/Renaissance.Py/issues/397",
                strict=True,
            ),
        ),
    ],
)
def test_cpp_pattern_does_not_match_other_code(code: str, pattern: str) -> None:
    """Assert a C++ pattern without placeholders does not match code with another operator or name."""
    assert_that(find(code, pattern), empty())
