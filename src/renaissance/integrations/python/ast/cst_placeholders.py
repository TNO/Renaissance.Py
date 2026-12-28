# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The nodes that the placeholders of a pattern stand for in a PythonCstNode tree."""

from collections import defaultdict, deque
lazy from collections.abc import Mapping

from libcst import Dot, Name

from renaissance.integrations import MATCH_ALL, MATCH_ONE
from renaissance.integrations.python.ast.cst_groups import MODULE_GROUP, compared_children
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode

# An argument or list element is not in here: `$a` in `f($a)` is its value, so it matches neither `k=1` nor `*b`.
_MATCH_ONE_KINDS = frozenset({"Expr", "ImportAlias", "Index", MODULE_GROUP, "Param"})
_MATCH_ALL_KINDS = frozenset(
    {"Arg", "Decorator", "Element", "Expr", "ImportAlias", "NameItem", "Param", "SubscriptElement", "TypeParam", "WithItem"}
)


def _outermost(name: PythonCstNode, parents: Mapping[PythonCstNode, PythonCstNode]) -> PythonCstNode:
    """Return the outermost node whose code is only the placeholder name and that name can stand for, or name itself."""
    is_match_all = name.name.startswith(MATCH_ALL)
    outermost = node = name
    while (node := parents.get(node)) is not None:
        code = node.signature.strip()
        if is_match_all:
            # `**$$kws` stands for whole arguments, such as `k=1` and `**d`, and `@$$d` for whole decorators.
            code = code.removeprefix({"Arg": "**", "Decorator": "@"}.get(node.parser_kind, ""))
        if code != name.name:
            break
        if node.parser_kind in (_MATCH_ALL_KINDS if is_match_all else _MATCH_ONE_KINDS):
            outermost = node
    return outermost


def may_stand_for(placeholder: PythonCstNode, node: PythonCstNode) -> bool:
    """Return whether a `$` placeholder may stand for node: not for one with a `*` or `**`, or for a dot of a module.

    It stands for a parameter with a default only if the pattern has a default there too.
    """
    has_star = bool(node.properties.get("star"))
    has_same_default = node.properties.get("has_default") == placeholder.properties.get("has_default")
    return not has_star and not isinstance(node.node, Dot) and has_same_default


def placeholders_in(root: PythonCstNode) -> dict[PythonCstNode, str]:
    """Return the compared nodes of root that are a placeholder, with the name of that placeholder.

    A placeholder stands for the outermost node with only its name as code, such as the whole argument for `$$a` in
    `f($$a)`. When the occurrences of a `$` placeholder are then different kinds of nodes, it stands for the name itself.
    """
    occurrences: defaultdict[str, list[PythonCstNode]] = defaultdict(list)
    parents: dict[PythonCstNode, PythonCstNode] = {}
    todo = deque([root])
    while todo:
        node = todo.popleft()
        if isinstance(node.node, Name) and node.name.startswith((MATCH_ALL, MATCH_ONE)):
            occurrences[node.name].append(node)
        children = compared_children(node)
        parents.update(dict.fromkeys(children, node))
        todo.extend(children)

    placeholders: dict[PythonCstNode, str] = {}
    for text, names in occurrences.items():
        nodes = [_outermost(name, parents) for name in names]
        fits_every_occurrence = len({node.parser_kind for node in nodes}) == 1
        placeholders.update(dict.fromkeys(nodes if text.startswith(MATCH_ALL) or fits_every_occurrence else names, text))
    return placeholders
