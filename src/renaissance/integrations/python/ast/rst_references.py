# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Bindings and uses of names in a PythonRstNode tree, resolved with the scope analysis of PythonCstNode."""

import ast
import sys

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.util import convert
from renaissance.syntax_tree.ast_node import ASTReference
from renaissance.utils.ast_utils import traverse
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode


def _named(node: PythonCstNode) -> PythonCstNode:
    """Return the child that names node, such as the `f` of `def f`, or node itself if no child does."""
    name = getattr(node.node, "name", None)
    return next((child for child in node.children if child.node is name), node)


def _binding(name: PythonCstNode) -> PythonCstNode:
    """Return the node that name binds: its parent if name names it, such as a `def` or a parameter, else name itself."""
    parent = name.parent
    return parent if parent is not None and _named(parent) is name else name


class RstScopes:
    """The references between the Name and Constant nodes of a PythonRstNode tree.

    They come from a PythonCstNode tree of the same source; a node of each tree is matched by its byte offset. A use in a
    string annotation is the whole string.
    """

    def __init__(self, root: PythonRstNode) -> None:
        """Parse the source of root's translation unit into a PythonCstNode tree, and index both trees by offset."""
        translation_unit = root.translation_unit
        if translation_unit is None:
            msg = "A tree without a translation unit has no source to resolve scopes in."
            raise ValueError(msg)
        source = translation_unit.content.decode(sys.getfilesystemencoding())
        cst_root = PythonCstNode.load_from_text(source, translation_unit.file_name)
        self._line_starts = translation_unit.line_starts
        self._cst_at: dict[int, PythonCstNode] = {}
        for cst_node in traverse(cst_root):
            if cst_node.parser_kind in {"Name", "SimpleString", "ConcatenatedString"}:
                # A concatenated string is visited before its first part, which begins at the same offset.
                self._cst_at.setdefault(cst_node.offset, cst_node)
        self._rst_at: dict[int, PythonRstNode] = {}
        for node in traverse(root):
            start = self._start(node)
            if start is not None:
                self._rst_at[start] = node

    def referenced_by(self, node: PythonRstNode) -> list[ASTReference[PythonRstNode]]:
        """Return the uses of the name that node binds, ordered by offset; empty if node binds none."""
        cst_name = self._cst_node(node)
        return self._to_rst(_binding(cst_name).referenced_by) if cst_name else []

    def references(self, node: PythonRstNode) -> list[ASTReference[PythonRstNode]]:
        """Return the bindings that node, a use of a name, resolves to; empty if node is not a resolved use."""
        cst_use = self._cst_node(node)
        return self._to_rst(cst_use.references) if cst_use else []

    def _start(self, node: PythonRstNode) -> int | None:
        """Return the byte offset where node, a Name or Constant of the source, begins; None for any other node.

        The offset comes from node's ast position: unlike PythonRstNode.offset, it excludes a decorator's `@`.
        """
        if node.parser_kind not in {"Name", "Constant"} or not isinstance(node.node, (ast.Name, ast.Constant)):
            return None
        return convert(self._line_starts, node.node.lineno, node.node.col_offset)

    def _cst_node(self, node: PythonRstNode) -> PythonCstNode | None:
        """Return the Name or string of the PythonCstNode tree where node begins, or None if there is none."""
        start = self._start(node)
        return None if start is None else self._cst_at.get(start)

    def _to_rst(self, references: list[ASTReference[PythonCstNode]]) -> list[ASTReference[PythonRstNode]]:
        """Return references with each node replaced by the PythonRstNode at the offset of its name.

        A reference to a node that has no such PythonRstNode, such as an import, is left out.
        """
        # TODO(FrancescoPezzella): ast has no Name node for the name that an import binds, so `import typing` gets no references.
        #  https://github.com/TNO/Renaissance.Py/issues/527
        rst_references: list[ASTReference[PythonRstNode]] = []
        for reference in references:
            rst_node = self._rst_at.get(_named(reference.node).offset)
            if rst_node is not None:
                rst_references.append(ASTReference(rst_node, reference.ref_kind, reference.properties))
        return rst_references
