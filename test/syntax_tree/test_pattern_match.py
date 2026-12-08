# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the PatternMatch container returned by pattern matching."""

import ast
import textwrap

import pytest
from hamcrest import assert_that, empty, equal_to, has_length
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree import PatternMatch
from renaissance.syntax_tree.match_finder import match_pattern


class TestPatternMatch:
    """AI: Tests for the PatternMatch container returned by pattern matching."""

    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        """AI: Build the shared Python factory and pattern factory used by the pattern-match tests."""
        self.factory = PythonFactory(PythonRstNode)
        self.pattern_factory = PythonPatternFactory(self.factory)

    @pytest.mark.skip("length on empty node")
    def test_empty_expansion_has_offset(self) -> None:
        """AI: Verify an empty ($$empty) expansion reports an empty value, no expansions, and the correct offset/length."""
        example_code = textwrap.dedent("""
        1
        2
        3
        4
        5
        6
        7
                """)
        atu = self.factory.create_from_text(example_code)
        pattern = self.pattern_factory.create_statements("2\n\n$$empty\n3")
        found = match_pattern(atu.children, pattern)
        assert_that(found, has_length(1))
        match = found[0]
        assert_that(match["$$empty"], equal_to(""))
        assert_that(match.expansions["$$empty"], empty())
        assert_that(match.offset_of("$$empty"), equal_to(5))
        assert_that(match.length_of("$$empty"), equal_to(0))

    def test_single_expansion_has_offset(self) -> None:
        """AI: Verify a single-value ($3) expansion reports its value and correct offset/length."""
        example_code = textwrap.dedent("""
        1
        2
        3
        4
        5
        6
        7
                """)
        atu = self.factory.create_from_text(example_code)
        pattern = self.pattern_factory.create_statements("2\n\n$3\n4")
        found = match_pattern(atu.children, pattern)
        assert_that(found, has_length(1))
        match = found[0]
        assert_that(match["$3"], equal_to("3"))
        assert_that(match.expansions["$3"], has_length(1))
        assert_that(match.offset_of("$3"), equal_to(5))
        assert_that(match.length_of("$3"), equal_to(1))

    def test_multi_expansion_has_offset(self) -> None:
        """AI: Verify a multi-value ($$other) expansion reports its joined value and correct offset/length."""
        example_code = textwrap.dedent("""
        1
        2
        3
        4
        5
        6
        7
                """)
        atu = self.factory.create_from_text(example_code)
        pattern = self.pattern_factory.create_statements("1\n\n$$other\n6")
        found = match_pattern(atu.children, pattern)
        assert_that(found, has_length(1))
        match = found[0]
        assert_that(match["$$other"], equal_to("2\n3\n4\n5"))
        assert_that(match.expansions["$$other"], has_length(4))
        assert_that(match.offset_of("$$other"), equal_to(3))
        assert_that(match.length_of("$$other"), equal_to(7))

    def test_match_referenced_by(self, mocker: MockerFixture) -> None:
        """AI: Verify match_referenced_by calls match_pattern once per referencing node."""
        node = mocker.Mock()
        reference = mocker.Mock()
        node.referenced_by = [reference, reference]
        reference.node = node
        pattern_match = PatternMatch([node, node, node], {}, [])
        mock_matcher = mocker.patch(
            "renaissance.syntax_tree.match_finder.MatchFinder.match_pattern",
            return_value=[pattern_match],
        )
        pattern_match.match_referenced_by([[node]], False)
        assert_that(mock_matcher.call_count, equal_to(6))

    def test_get_key_redirect_to_expansion_signature(self, mocker: MockerFixture) -> None:
        """AI: Verify __getitem__ resolves plain keys, placeholder node signatures, and missing keys to an empty string."""
        node = mocker.Mock()
        node.signature = "name_1"
        pattern_match = PatternMatch([], {"key": ["name_1"], "$node": [PythonRstNode(ast.Name("node_name"))], "empty": []}, "patterns")
        assert_that(pattern_match["key"], equal_to("name_1"))
        assert_that(pattern_match["$node"], equal_to("node_name"))
        assert_that(pattern_match["empty"], equal_to(""))
