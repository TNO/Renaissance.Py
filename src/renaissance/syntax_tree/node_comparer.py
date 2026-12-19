# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Structural comparison of syntax-tree nodes, configured by a parser binding."""

lazy from collections.abc import Callable

lazy from renaissance.syntax_tree.node_protocol import NodeProtocol


class NodeComparer:
    """Compares nodes structurally: by parser kind, relevant properties and relevant children.

    A property is an entry of the `properties` of a node. A parser binding decides which properties and child nodes are
    relevant.
    """

    def __init__(self, is_relevant_property: Callable[[str], bool], is_relevant_node: Callable[[NodeProtocol], bool]) -> None:
        """Compare only the properties whose name is_relevant_property accepts and the children is_relevant_node accepts."""
        self._is_relevant_property = is_relevant_property
        self._is_relevant_node = is_relevant_node

    def are_nodes_equal(self, first: NodeProtocol, second: NodeProtocol) -> bool:
        """Return whether both nodes are structurally equal.

        They are when they have the same parser kind and equal relevant properties, and their relevant children are
        equal in number and pairwise structurally equal.
        """
        if first.parser_kind != second.parser_kind or self._relevant_properties(first) != self._relevant_properties(second):
            return False
        first_children = self._relevant_children(first)
        second_children = self._relevant_children(second)
        if len(first_children) != len(second_children):
            return False
        return all(self.are_nodes_equal(mine, other) for mine, other in zip(first_children, second_children, strict=True))

    def _relevant_properties(self, node: NodeProtocol) -> dict[str, object]:
        """Return the relevant properties of node by name."""
        return {name: value for name, value in node.properties.items() if self._is_relevant_property(name)}

    def _relevant_children(self, node: NodeProtocol) -> list[NodeProtocol]:
        """Return the relevant children of node, in source order."""
        return [child for child in node.children if self._is_relevant_node(child)]
