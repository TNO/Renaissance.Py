# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The nodes that the placeholders of a pattern stand for in a PythonCstNode tree."""

from collections import defaultdict

from libcst import Arg, Element, Expr, ImportAlias, Index, Name, NameItem, Param, SubscriptElement, TypeParam, WithItem
lazy from libcst import CSTNode

from renaissance.integrations import MATCH_ALL, MATCH_ONE
from renaissance.utils.ast_utils import traverse
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode

# An argument or list element is not in here: `$a` in `f($a)` is its value, so it matches neither `k=1` nor `*b`.
_MATCH_ONE_TYPES = (Expr, ImportAlias, Index, Param)
_MATCH_ALL_TYPES = (Arg, Element, Expr, ImportAlias, NameItem, Param, SubscriptElement, TypeParam, WithItem)


def _outermost(name: PythonCstNode, root: PythonCstNode, types: tuple[type[CSTNode], ...]) -> PythonCstNode:
    """Return the outermost node of one of types within root whose code is only name, or name itself if there is none."""
    outermost = node = name
    while node is not root and node.parent is not None and node.parent.signature.strip() == name.name:
        node = node.parent
        if isinstance(node.node, types):
            outermost = node
    return outermost


def is_plain(node: PythonCstNode) -> bool:
    """Return whether node has no `*` or `**` before it and, if it is a parameter, no default."""
    has_default = isinstance(node.node, Param) and node.node.default is not None
    return not node.properties.get("star") and not has_default


def placeholders_in(root: PythonCstNode) -> dict[PythonCstNode, str]:
    """Return the nodes in the tree of root that are a placeholder, with the name of that placeholder.

    A placeholder stands for the outermost node with only its name as code, such as the whole argument for `$$a` in
    `f($$a)`. When the occurrences of a `$` placeholder are then different kinds of nodes, it stands for the name itself.
    """
    occurrences: defaultdict[str, list[PythonCstNode]] = defaultdict(list)
    for node in traverse(root):
        if isinstance(node.node, Name) and node.name.startswith((MATCH_ALL, MATCH_ONE)):
            occurrences[node.name].append(node)

    placeholders: dict[PythonCstNode, str] = {}
    for text, names in occurrences.items():
        is_match_all = text.startswith(MATCH_ALL)
        types = _MATCH_ALL_TYPES if is_match_all else _MATCH_ONE_TYPES
        nodes = [_outermost(name, root, types) for name in names]
        fits_every_occurrence = len({node.parser_kind for node in nodes}) == 1
        placeholders.update(dict.fromkeys(nodes if is_match_all or fits_every_occurrence else names, text))
    return placeholders
