# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for NodeComparer on the nodes of a minimal parser binding."""

from dataclasses import dataclass, field

import pytest
from hamcrest import assert_that, not_

from node_matchers import structurally_equal_to
from renaissance.syntax_tree.node_comparer import NodeComparer
from renaissance.syntax_tree.semantic_kind import SemanticKind
lazy from renaissance.syntax_tree.node_protocol import NodeProtocol


@dataclass(eq=False)
class Node:
    """A node of a minimal parser binding."""

    parser_kind: str
    properties: dict[str, str] = field(default_factory=dict[str, str])
    children: list[Node] = field(default_factory=list["Node"])
    semantic_kind: SemanticKind = SemanticKind.NODE
    parent: Node | None = None
    signature: str = ""
    name: str = ""


def _name(identifier: str, line: str = "1") -> Node:
    """Return a Name node for identifier on line."""
    return Node("Name", {"id": identifier, "line": line})


def _call(*children: Node) -> Node:
    """Return a Call node with children: the called name and its arguments."""
    return Node("Call", children=list(children))


COMMENT = Node("Comment")
COMPARER = NodeComparer(
    is_relevant_property=lambda name: name != "line",
    is_relevant_node=lambda node: node is not COMMENT,
)


class TestNodeComparer:
    """Tests for NodeComparer on the nodes of a minimal parser binding."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param(_name("x"), _name("x"), id="same-property"),
            pytest.param(_name("x", line="1"), _name("x", line="2"), id="other-irrelevant-property"),
            pytest.param(Node("Name", {"id": "x"}), _name("x"), id="absent-irrelevant-property"),
            pytest.param(_call(_name("f"), _name("x")), _call(_name("f"), _name("x")), id="same-children"),
            pytest.param(_call(_name("f"), COMMENT, _name("x")), _call(_name("f"), _name("x")), id="irrelevant-child-in-first"),
            pytest.param(_call(_name("f"), _name("x")), _call(_name("f"), COMMENT, _name("x")), id="irrelevant-child-in-second"),
        ],
    )
    def test_equal_nodes(self, first: NodeProtocol, second: NodeProtocol) -> None:
        """Nodes of the same parser kind with equal relevant properties and equal relevant children are equal."""
        assert_that(first, structurally_equal_to(second, COMPARER))

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param(_name("x"), _name("y"), id="other-property"),
            pytest.param(_name("x"), Node("Name", {"line": "1"}), id="absent-property"),
            pytest.param(Node("Yield"), Node("YieldFrom"), id="other-kind"),
            pytest.param(_call(_name("f"), _name("x")), _call(_name("f"), _name("y")), id="other-child"),
            pytest.param(_call(_name("f"), _name("x"), _name("y")), _call(_name("f"), _name("x")), id="extra-child-in-first"),
            pytest.param(_call(_name("f"), _name("x")), _call(_name("f"), _name("x"), _name("y")), id="extra-child-in-second"),
            pytest.param(
                _call(_name("f"), _call(_name("g"), _name("x"))),
                _call(_name("f"), _call(_name("g"), _name("y"))),
                id="other-grandchild",
            ),
        ],
    )
    def test_unequal_nodes(self, first: NodeProtocol, second: NodeProtocol) -> None:
        """Nodes that differ in parser kind, in a relevant property or in a relevant child, at any depth, are not equal."""
        assert_that(first, not_(structurally_equal_to(second, COMPARER)))
