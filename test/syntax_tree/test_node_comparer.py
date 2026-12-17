# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for NodeComparer on nodes used as-is, without a wrapper."""

from dataclasses import dataclass, field

import pytest
from hamcrest import assert_that, not_

from node_matchers import structurally_equal_to
from renaissance.syntax_tree.node_comparer import HasChildren, NodeComparer


@dataclass(eq=False)
class Name:
    """A leaf node with an identifier and a comment."""

    id: str
    comment: str = ""
    children: list[HasChildren] = field(default_factory=list[HasChildren])


@dataclass(eq=False)
class Label:
    """A leaf node with the same properties as Name, but of another kind."""

    id: str
    comment: str = ""
    children: list[HasChildren] = field(default_factory=list[HasChildren])


@dataclass(eq=False)
class Comment:
    """A comment node."""

    text: str
    children: list[HasChildren] = field(default_factory=list[HasChildren])


@dataclass(eq=False)
class Call:
    """A node whose children are the called name and its arguments."""

    children: list[HasChildren]


class Unreadable:
    """A leaf node with an identifier and a comment that fails when it is read."""

    def __init__(self, identifier: str) -> None:
        """Create a leaf node without children."""
        self.id = identifier
        self.children: list[HasChildren] = []

    @property
    def comment(self) -> str:
        """Raise AssertionError."""
        msg = "The comment of an Unreadable node was read."
        raise AssertionError(msg)


def _is_relevant_property(name: str) -> bool:
    """Return whether the property called name takes part in a comparison: any property but comment and children."""
    return name not in {"comment", "children"}


def _is_relevant_node(node: HasChildren) -> bool:
    """Return whether node takes part in a comparison: any node but a Comment."""
    return not isinstance(node, Comment)


COMPARER = NodeComparer(_is_relevant_property, _is_relevant_node)


class TestNodeComparer:
    """Tests for NodeComparer on nodes used as-is, without a wrapper."""

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param(Name("x"), Name("x"), id="same-property"),
            pytest.param(Name("x", comment="a"), Name("x", comment="b"), id="other-irrelevant-property"),
            pytest.param(Call([Name("f"), Name("x")]), Call([Name("f"), Name("x")]), id="same-children"),
            pytest.param(Call([Name("f"), Comment("a"), Name("x")]), Call([Name("f"), Name("x")]), id="irrelevant-child-in-first"),
            pytest.param(Call([Name("f"), Name("x")]), Call([Name("f"), Comment("a"), Name("x")]), id="irrelevant-child-in-second"),
        ],
    )
    def test_equal_nodes(self, first: HasChildren, second: HasChildren) -> None:
        """Nodes of the same class with equal relevant properties and equal relevant children are equal."""
        assert_that(first, structurally_equal_to(second, COMPARER))

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            pytest.param(Name("x"), Name("y"), id="other-property"),
            pytest.param(Name("x"), Label("x"), id="other-class"),
            pytest.param(Call([Name("f"), Name("x")]), Call([Name("f"), Name("y")]), id="other-child"),
            pytest.param(Call([Name("f"), Name("x"), Name("y")]), Call([Name("f"), Name("x")]), id="extra-child-in-first"),
            pytest.param(Call([Name("f"), Name("x")]), Call([Name("f"), Name("x"), Name("y")]), id="extra-child-in-second"),
            pytest.param(
                Call([Name("f"), Call([Name("g"), Name("x")])]),
                Call([Name("f"), Call([Name("g"), Name("y")])]),
                id="other-grandchild",
            ),
        ],
    )
    def test_unequal_nodes(self, first: HasChildren, second: HasChildren) -> None:
        """Nodes that differ in class, in a relevant property or in a relevant child, at any depth, are not equal."""
        assert_that(first, not_(structurally_equal_to(second, COMPARER)))

    def test_irrelevant_property_is_not_read(self) -> None:
        """An irrelevant property is never read, so it may be expensive or fail."""
        assert_that(Unreadable("x"), structurally_equal_to(Unreadable("x"), COMPARER))
