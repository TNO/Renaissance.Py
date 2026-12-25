# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The comparison of the nodes in a PythonCstNode tree: without layout, and with a group for each kind of child."""

from typing import override
lazy from collections.abc import Sequence

from libcst import (
    Arg,
    Asynchronous,
    Call,
    ClassDef,
    Else,
    For,
    FunctionDef,
    If,
    ImportFrom,
    LazyImportFrom,
    Param,
    Parameters,
    Try,
    TryStar,
    TypeAlias,
    TypeParameters,
    While,
)

from renaissance.integrations.python.ast.cst_node import PythonCstNode, is_layout
from renaissance.syntax_tree.node_comparer import NodeComparer
from renaissance.syntax_tree.semantic_kind import SemanticKind
lazy from renaissance.syntax_tree.ast_node import ASTReference
lazy from renaissance.syntax_tree.node_protocol import NodeProtocol

MODULE_GROUP = "module"


class PythonCstGroup(PythonCstNode):
    """Some nodes seen as one, such as the decorators of a function, or the dots and the name of a relative module.

    A group is not in the tree: only CST_NODE_COMPARER gives it, and its children keep their own parent.
    """

    def __init__(self, parser_kind: str, owner: PythonCstNode, children: Sequence[PythonCstNode]) -> None:
        """Create a group of children, which are nodes within owner."""
        self.parent = owner
        self.root = owner.root
        self.translation_unit = owner.translation_unit
        self.node = owner.node
        self.children = list(children)
        self.translation_unit.compared_children[self] = list(children)
        self.is_statement = False
        self.parser_kind = parser_kind
        self.semantic_kind = SemanticKind.NODE
        self.is_implicit = True
        self.show_props = False
        self.text = self.signature

    @override
    def __str__(self) -> str:
        """Return the source code of the group."""
        return self.signature

    @override
    def __repr__(self) -> str:
        """Return the kind and the children of the group."""
        return f"{type(self).__name__}({self.parser_kind!r}, {self.children!r})"

    @property
    @override
    def signature(self) -> str:
        """Return the source code from the first child to the last, or an empty string without children."""
        return self.translation_unit.source_between(self.offset, self.end_offset)

    @property
    @override
    def offset(self) -> int:
        """Return the offset where the first child begins, or 0 without children."""
        return self.children[0].offset if self.children else 0

    @property
    @override
    def end_offset(self) -> int:
        """Return the offset where the last child ends, or 0 without children."""
        return self.children[-1].end_offset if self.children else 0

    @property
    @override
    def name(self) -> str:
        """Return an empty string: a group declares nothing."""
        return ""

    @property
    @override
    def properties(self) -> dict[str, object]:
        """Return no values: they are in the children."""
        return {}

    @property
    @override
    def references(self) -> list[ASTReference[PythonCstNode]]:
        """Return no definitions: the children use them."""
        return []

    @property
    @override
    def referenced_by(self) -> list[ASTReference[PythonCstNode]]:
        """Return no uses: a group declares nothing."""
        return []

    @property
    @override
    def preceding_sibling(self) -> PythonCstNode | None:
        """Return the node before the first child, or None."""
        return self.children[0].preceding_sibling if self.children else None

    @property
    @override
    def next_sibling(self) -> PythonCstNode | None:
        """Return the node after the last child, or None."""
        return self.children[-1].next_sibling if self.children else None


class PythonCstBareParameter(PythonCstGroup):
    """The name and annotation of a parameter, without its star and default: `a: int` in `a: int = 1`."""

    def __init__(self, parameter: PythonCstNode, node: Param) -> None:
        """Create the group for parameter, which wraps node."""
        wrappers = parameter.translation_unit.wrappers
        super().__init__(parameter.parser_kind, parameter, [wrappers[part] for part in (node.name, node.annotation) if part is not None])
        self.parent = parameter.parent
        self.semantic_kind = parameter.semantic_kind
        self._parameter = parameter
        self._has_default = node.default is not None

    @property
    @override
    def name(self) -> str:
        """Return the name of the parameter."""
        return self._parameter.name

    @property
    @override
    def properties(self) -> dict[str, object]:
        """Return whether the parameter has a default, and no star: its group tells the kind of parameter."""
        values: dict[str, object] = {"star": ""}
        if self._has_default:
            values["has_default"] = True
        return values

    @property
    @override
    def references(self) -> list[ASTReference[PythonCstNode]]:
        """Return the definitions that the parameter uses."""
        return self._parameter.references

    @property
    @override
    def referenced_by(self) -> list[ASTReference[PythonCstNode]]:
        """Return the uses of the parameter."""
        return self._parameter.referenced_by


def _parameter_groups(node: PythonCstNode, parameters: Parameters) -> list[PythonCstNode]:
    """Return a group for each kind of parameter, and one for the defaults of the positional and of the keyword-only ones."""
    wrappers = node.translation_unit.wrappers

    def without_star_and_default(parameter: Param) -> PythonCstNode:
        is_bare = not parameter.star and parameter.default is None
        return wrappers[parameter] if is_bare else PythonCstBareParameter(wrappers[parameter], parameter)

    kinds = {
        "posonly_params": parameters.posonly_params,
        "params": parameters.params,
        "star_arg": [parameters.star_arg] if isinstance(parameters.star_arg, Param) else [],
        "kwonly_params": parameters.kwonly_params,
        "star_kwarg": [parameters.star_kwarg] if parameters.star_kwarg else [],
    }
    defaults = {
        "defaults": [*parameters.posonly_params, *parameters.params],
        "kwonly_defaults": parameters.kwonly_params,
    }
    return [
        *(PythonCstGroup(kind, node, [without_star_and_default(parameter) for parameter in members]) for kind, members in kinds.items()),
        *(
            PythonCstGroup(kind, node, [wrappers[parameter.default] for parameter in members if parameter.default])
            for kind, members in defaults.items()
        ),
    ]


def _is_keyword(argument: Arg) -> bool:
    """Return whether argument is a keyword argument, named (`k=1`) or unpacked (`**d`)."""
    return argument.keyword is not None or argument.star == "**"


def _groups(node: PythonCstNode) -> list[PythonCstNode]:
    """Return the groups for the children of node that libcst has in a list or can leave out, also when there are none."""
    wrappers = node.translation_unit.wrappers
    cst = node.node
    groups: dict[str, Sequence[PythonCstNode]] = {}
    if isinstance(cst, (ClassDef, FunctionDef)):
        groups["decorators"] = [wrappers[decorator] for decorator in cst.decorators]
    if isinstance(cst, (ClassDef, FunctionDef, TypeAlias)):
        groups["type_parameters"] = [wrappers[param] for param in cst.type_parameters.params] if cst.type_parameters else []
    if isinstance(cst, (Call, ClassDef)):
        arguments = cst.args if isinstance(cst, Call) else [*cst.bases, *cst.keywords]
        groups["args"] = [wrappers[argument] for argument in arguments if not _is_keyword(argument)]
        groups["keywords"] = [wrappers[argument] for argument in arguments if _is_keyword(argument)]
    if isinstance(cst, (ImportFrom, LazyImportFrom)):
        groups[MODULE_GROUP] = [wrappers[part] for part in (*cst.relative, cst.module) if part is not None]
    if isinstance(cst, (For, If, Try, TryStar, While)):
        # `elif x:` is the statement `if x:` in an `else`.
        otherwise = cst.orelse
        groups["orelse"] = wrappers[otherwise.body].children if isinstance(otherwise, Else) else [wrappers[otherwise]] if otherwise else []
    return [PythonCstGroup(kind, node, children) for kind, children in groups.items()]


def _grouped_children(node: PythonCstNode) -> list[PythonCstNode]:
    """Return the groups of node, and then its children that are in no group and are not layout."""
    if isinstance(node.node, Parameters):
        return _parameter_groups(node, node.node)
    groups = _groups(node)
    grouped = {child for group in groups for child in group.children}
    # The children of these are in a group, and the parser kind of a statement tells whether it is async.
    left_out = (Asynchronous, Else, TypeParameters) if node.is_statement else ()
    others = [child for child in node.children if child not in grouped and not isinstance(child.node, left_out) and not is_layout(child)]
    return [*groups, *others]


def compared_children(node: PythonCstNode) -> list[PythonCstNode]:
    """Return the children that node is compared by: groups of the children that ast keeps in separate lists, and no layout.

    Each call returns the same nodes. The parameters of `a, *b` and `a, b` are in other groups, and so are the arguments
    of `f(1)` and `f(k=1)`.
    """
    known_children = node.translation_unit.compared_children
    if node not in known_children:
        known_children[node] = _grouped_children(node)
    return known_children[node]


class _CstNodeComparer(NodeComparer):
    """Compares the nodes of a PythonCstNode tree by their compared_children."""

    @override
    def relevant_children(self, node: NodeProtocol) -> list[NodeProtocol]:
        """Return the compared children of node, or the children of a pattern, which has only those."""
        return [*compared_children(node)] if isinstance(node, PythonCstNode) else super().relevant_children(node)


CST_NODE_COMPARER = _CstNodeComparer(
    # The properties of a PythonCstNode hold no layout, and neither do its compared children.
    is_relevant_property=lambda _name: True,
    is_relevant_node=lambda _node: True,
)
