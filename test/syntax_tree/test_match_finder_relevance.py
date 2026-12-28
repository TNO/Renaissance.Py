# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests that the pattern matcher ignores what the parser binding of the pattern finds irrelevant."""

from dataclasses import dataclass, field

import pytest
from hamcrest import assert_that, equal_to, not_

from node_matchers import matches_pattern
from renaissance.syntax_tree.match_finder import is_match
from renaissance.syntax_tree.node_comparer import NodeComparer
from renaissance.syntax_tree.semantic_kind import SemanticKind
lazy from renaissance.syntax_tree.node_protocol import NodeProtocol

COMPARES_EVERYTHING = NodeComparer(
    is_relevant_property=lambda _name: True,
    is_relevant_node=lambda _node: True,
)
IGNORES_LINE_AND_TYPE = NodeComparer(
    is_relevant_property=lambda name: name not in {"line", "type"},
    is_relevant_node=lambda _node: True,
)
IGNORES_COMMENTS = NodeComparer(
    is_relevant_property=lambda _name: True,
    is_relevant_node=lambda node: node.parser_kind != "Comment",
)


@dataclass(eq=False)
class Node:
    """A node of a minimal parser binding, with the comparer of that binding."""

    parser_kind: str
    properties: dict[str, str] = field(default_factory=dict[str, str])
    children: list[Node] = field(default_factory=list["Node"])
    comparer: NodeComparer = COMPARES_EVERYTHING
    semantic_kind: SemanticKind = SemanticKind.NODE
    parent: Node | None = None
    signature: str = ""
    name: str = ""


LINE_AND_TYPE = {"line": "1", "type": "int"}
OTHER_LINE_OR_TYPE = pytest.mark.parametrize(
    "properties",
    [
        pytest.param({"line": "2", "type": "int"}, id="other-line"),
        pytest.param({"line": "1", "type": "str"}, id="other-type"),
    ],
)
CALL_WITH_COMMENT: NodeProtocol = Node("Call", children=[Node("Name"), Node("Comment"), Node("Argument")])


def _name(properties: dict[str, str]) -> NodeProtocol:
    """Return a Name node with properties."""
    return Node("Name", properties)


def _call_pattern(comparer: NodeComparer) -> Node:
    """Return a pattern for a call without a comment, whose binding compares nodes with comparer."""
    return Node("Call", children=[Node("Name", comparer=comparer), Node("Argument", comparer=comparer)], comparer=comparer)


class TestMatchFinderRelevance:
    """Tests that the parser binding decides which properties and children the matcher compares."""

    @OTHER_LINE_OR_TYPE
    def test_irrelevant_property_may_differ(self, properties: dict[str, str]) -> None:
        """A pattern matches a node with another value for an irrelevant property."""
        assert_that(_name(properties), matches_pattern(Node("Name", LINE_AND_TYPE, comparer=IGNORES_LINE_AND_TYPE)))

    @OTHER_LINE_OR_TYPE
    def test_relevant_property_must_be_equal(self, properties: dict[str, str]) -> None:
        """A pattern does not match a node with another value for a relevant property."""
        assert_that(_name(properties), not_(matches_pattern(Node("Name", LINE_AND_TYPE, comparer=COMPARES_EVERYTHING))))

    def test_irrelevant_child_is_skipped(self) -> None:
        """A pattern matches a node with an extra irrelevant child."""
        assert_that(CALL_WITH_COMMENT, matches_pattern(_call_pattern(IGNORES_COMMENTS)))

    def test_relevant_child_must_match(self) -> None:
        """A pattern does not match a node with an extra relevant child."""
        assert_that(CALL_WITH_COMMENT, not_(matches_pattern(_call_pattern(COMPARES_EVERYTHING))))


@pytest.mark.parametrize(
    ("child", "captures"),
    [
        pytest.param("Argument", {"$t": ["int"]}, id="match"),
        pytest.param("Comment", {}, id="mismatch-after-a-capture"),
    ],
)
def test_is_match_captures_only_when_the_node_matches(child: str, captures: dict[str, list[str]]) -> None:
    """A node that does not match leaves the captures of the caller as they were."""
    captured: dict[str, list[str]] = {}
    is_match(Node("Call", {"type": "int"}, [Node(child)]), Node("Call", {"type": "$t"}, [Node("Argument")]), captured)
    assert_that(captured, equal_to(captures))
