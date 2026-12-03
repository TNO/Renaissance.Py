# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the Clang-based LST adapter."""

from pathlib import Path

from hamcrest import assert_that, greater_than, has_length, is_

from renaissance.core.model import traverse
from renaissance.parser_bindings.clang.libclang.clang_adapter import ClangAdapter
from renaissance.parser_bindings.tree_sitter import LST

TARGETS = Path(__file__).parents[4] / "features" / "targets"


class TestClangAdapter:
    """AI: Tests for the Clang-based LST adapter."""

    def test_parse_cpp_file(self) -> None:
        """AI: Verify parsing a C++ example file produces a traversable LST."""
        adapter = ClangAdapter()
        lst = adapter.parse(TARGETS / "cpp_example.cpp")
        assert_that(lst, is_(LST))
        assert_that(list(traverse(lst.root)), has_length(greater_than(0)))
