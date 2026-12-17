# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Hamcrest matchers for syntax-tree nodes."""

from typing import override

from hamcrest.core.base_matcher import BaseMatcher
from renaissance.syntax_tree.node_comparer import HasChildren, NodeComparer
lazy from hamcrest.core.description import Description

from renaissance.syntax_tree.match_finder import is_match
from renaissance.syntax_tree.node_protocol import NodeProtocol


class StructurallyEqualTo(BaseMatcher[HasChildren]):
    """Matches a node that a NodeComparer finds structurally equal to the expected node."""

    def __init__(self, expected: HasChildren, comparer: NodeComparer) -> None:
        """Match the nodes that comparer finds structurally equal to expected."""
        self.expected = expected
        self.comparer = comparer

    @override
    def _matches(self, item: HasChildren) -> bool:
        """Return whether the comparer finds item structurally equal to the expected node."""
        return self.comparer.are_nodes_equal(item, self.expected)

    @override
    def describe_to(self, description: Description) -> None:
        """Describe the expected node."""
        description.append_text("a node structurally equal to ").append_description_of(self.expected)


class MatchesPattern(BaseMatcher[NodeProtocol]):
    """Matches a node that a pattern node matches."""

    def __init__(self, pattern: NodeProtocol) -> None:
        """Match the nodes that pattern matches."""
        self.pattern = pattern

    @override
    def _matches(self, item: NodeProtocol) -> bool:
        """Return whether the pattern matches item."""
        return is_match(item, self.pattern)

    @override
    def describe_to(self, description: Description) -> None:
        """Describe the pattern."""
        description.append_text("a node that matches ").append_description_of(self.pattern)


def structurally_equal_to(expected: HasChildren, comparer: NodeComparer) -> StructurallyEqualTo:
    """Return a matcher for the nodes that comparer finds structurally equal to expected."""
    return StructurallyEqualTo(expected, comparer)


def matches_pattern(pattern: NodeProtocol) -> MatchesPattern:
    """Return a matcher for the nodes that pattern matches."""
    return MatchesPattern(pattern)
