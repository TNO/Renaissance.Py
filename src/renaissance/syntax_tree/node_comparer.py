# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Structural comparison of syntax-tree nodes, configured by a parser binding."""

from typing import Protocol, Self
lazy from collections.abc import Callable, Sequence


class HasChildren(Protocol):
    """A node with child nodes: the only member NodeComparer requires."""

    @property
    def children(self) -> Sequence[Self]:
        """Direct child nodes, in source order."""
        ...


class NodeComparer:
    """Compares nodes structurally: by class, relevant properties and relevant children.

    A property is a public attribute of the node that is not callable, read with getattr. A parser binding decides which
    properties and child nodes are relevant; it excludes navigation members such as `parent` and `children`.
    """

    def __init__(self, is_relevant_property: Callable[[str], bool], is_relevant_node: Callable[[HasChildren], bool]) -> None:
        """Compare only the properties whose name is_relevant_property accepts and the children is_relevant_node accepts."""
        self._is_relevant_property = is_relevant_property
        self._is_relevant_node = is_relevant_node

    def are_nodes_equal(self, first: HasChildren, second: HasChildren) -> bool:
        """Return whether both nodes are structurally equal.

        They are when they have the same class and equal relevant properties, and their relevant children are equal in
        number and pairwise structurally equal. An irrelevant property is never read.
        """
        if type(first) is not type(second) or self._properties(first) != self._properties(second):
            return False
        first_children = self._relevant_children(first)
        second_children = self._relevant_children(second)
        if len(first_children) != len(second_children):
            return False
        return all(self.are_nodes_equal(mine, other) for mine, other in zip(first_children, second_children, strict=True))

    def _properties(self, node: HasChildren) -> dict[str, object]:
        """Return the relevant properties of node by name."""
        return {
            name: value
            for name in dir(node)
            if not name.startswith("_") and self._is_relevant_property(name) and not callable(value := getattr(node, name))
        }

    def _relevant_children(self, node: HasChildren) -> list[HasChildren]:
        """Return the relevant children of node, in source order."""
        return [child for child in node.children if self._is_relevant_node(child)]
