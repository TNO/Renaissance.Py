# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Factories for creating Python AST/pattern nodes for parsing and pattern matching."""

import ast
import re
lazy from collections.abc import Sequence
lazy from pathlib import Path

from renaissance.integrations import MATCH_ALL, MATCH_ONE
from renaissance.integrations.python.ast.ast_node import ASTExtension
from renaissance.integrations.python.ast.cst_groups import CST_NODE_COMPARER
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.cst_placeholders import may_stand_for, placeholders_in
from renaissance.integrations.python.ast.rst_node import RST_NODE_COMPARER, PythonRstNode
from renaissance.syntax_tree.pattern_kind import PatternKind
from renaissance.syntax_tree.semantic_kind import SemanticKind
from renaissance.utils.ast_utils import replace_dollar, use_dollar
lazy from renaissance.syntax_tree.node_protocol import NodeProtocol

_MATCH_ALL_RE = re.compile(r"^" + re.escape(MATCH_ALL) + r"\w+$")
_MATCH_ONE_RE = re.compile(r"^" + re.escape(MATCH_ONE) + r"\w+$")

# TODO(FrancescoPezzella): a placeholder outside these kinds silently becomes a text match.
#  https://github.com/TNO/Renaissance.Py/issues/387
_PLACEHOLDER_PARSER_KINDS = frozenset(
    {"Name", "Expr", "alias", "arg", "Param", "ImportFromModule", "keyword", "TypeVar", "ParamSpec", "TypeVarTuple"}
)


def _is_annotated_parameter(node: object) -> bool:
    """Return whether node wraps a parameter with an annotation, as in `$a: int`.

    Its name is then a placeholder of its own, and the annotation is compared.
    """
    parameter = getattr(node, "node", None)
    return isinstance(parameter, ast.arg) and parameter.annotation is not None


def _is_type_parameter(node: object) -> bool:
    """Return whether node wraps a type parameter, as in `[$t]`, `[**$p]` or `[*$ts]`.

    A `$` placeholder is then its name, and the rest is compared. A `$$` placeholder, as in `[$$tps]`, is the whole list.
    """
    return isinstance(getattr(node, "node", None), ast.type_param)


def _placeholder_name(node: NodeProtocol) -> str:
    """Return the name a pattern node carries, without the `**` of an unpacked keyword argument such as `**$$kws`."""
    return node.name.removeprefix("**") if node.parser_kind == "keyword" else node.name


class PythonPattern:
    """AI: Wrap a Python AST/RST node as a matchable pattern, detecting match-all/match-one placeholders."""

    def __init__(self, node, parent: PythonPattern | None = None, cst_placeholders: dict[PythonCstNode, str] | None = None) -> None:
        """Wrap a Python node and its children as a matchable pattern, detecting match-all/match-one placeholders.

        cst_placeholders holds the placeholders of the whole pattern; without it, they are looked up in the tree of node.
        """
        self.node: PythonRstNode | PythonCstNode = node
        self.parent = parent
        if type(node) is str:
            print(node)
            return
        self.parser_kind = getattr(node, "parser_kind", type(node).__name__)
        self.semantic_kind = getattr(node, "semantic_kind", SemanticKind.NODE)
        self.kind_key = getattr(node, "kind_key", self.parser_kind)
        # Without a NodeComparer, the matcher compares all properties and children of a node.
        if isinstance(node, PythonRstNode):
            self.comparer = RST_NODE_COMPARER
        else:
            self.comparer = CST_NODE_COMPARER if isinstance(node, PythonCstNode) else None
        self.pattern_kind = None
        if cst_placeholders is None and isinstance(node, PythonCstNode):
            cst_placeholders = placeholders_in(node)
        self._cst_placeholders = cst_placeholders or {}
        self._derive_pattern_kind(node)

        self.properties: dict = node.properties
        compared_children: Sequence[NodeProtocol] = self.comparer.relevant_children(node) if self.comparer else node.children
        self.children: list[PythonPattern] = [PythonPattern(child, self, cst_placeholders) for child in compared_children]
        self.signature: str = node.signature
        if self.pattern_kind and isinstance(node, PythonCstNode):
            self.name: str = use_dollar(self._cst_placeholders[node])
        elif hasattr(node, "name") and node.name:
            self.name = use_dollar(_placeholder_name(node))
        else:
            self.name = ""

    def __repr__(self) -> str:
        """AI: Return a dollar-escaped repr of the wrapped node."""
        return use_dollar(str(self.node))

    def accepts(self, node: NodeProtocol) -> bool:
        """Return whether this node, if it is a `$` placeholder, may stand for node.

        On a PythonCstNode tree it does not stand for `*a`, `**a` or `a=1`, which are valid in fewer places than `a`.
        """
        # TODO(FrancescoPezzella): on a PythonRstNode tree `$x` still stands for `*a`, so replacing `f($a)` with `g(x=$a)`
        #  turns `f(*a)` into the invalid `g(x=*a)`.
        #  https://github.com/TNO/Renaissance.Py/issues/503
        return not (isinstance(self.node, PythonCstNode) and isinstance(node, PythonCstNode)) or may_stand_for(self.node, node)

    def _derive_pattern_kind(self, node) -> None:
        """Set pattern_kind to MATCH_ONE or MATCH_ALL when node is a `$x` or `$$x` placeholder.

        A type parameter and an unpacked keyword argument, as in `**$$kws`, can be placeholders as well.
        """
        if isinstance(node, PythonCstNode):
            placeholder = self._cst_placeholders.get(node)
            if placeholder:
                self.pattern_kind = PatternKind.MATCH_ALL if placeholder.startswith(MATCH_ALL) else PatternKind.MATCH_ONE
            return

        if isinstance(node, ast.arg):
            signature = node.arg
        elif isinstance(node, ast.Name):
            signature = node.id
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Name):
            signature = node.value.id
        elif isinstance(node, ast.AST):
            signature = str(node)
        else:
            signature = _placeholder_name(node)

        if node.parser_kind in _PLACEHOLDER_PARSER_KINDS and not _is_annotated_parameter(node):
            if _MATCH_ALL_RE.prefixmatch(signature):
                self.pattern_kind = PatternKind.MATCH_ALL
            elif _MATCH_ONE_RE.prefixmatch(signature) and not _is_type_parameter(node):
                self.pattern_kind = PatternKind.MATCH_ONE


class PythonFactory:
    """AI: Factory for creating Python AST nodes of a configured node-implementation type."""

    def __init__(self, clazz: type[PythonRstNode | PythonCstNode | ast.AST]) -> None:
        """AI: Configure a factory that creates Python AST nodes of the given node-implementation type."""
        self.clazz = clazz
        if clazz == ast.AST:
            clazz.load_from_text = ASTExtension.load_from_ast
            # matcher
            clazz.node = ASTExtension.ast_node
            clazz.parser_kind = ASTExtension.parser_kind
            clazz.semantic_kind = ASTExtension.semantic_kind
            clazz.properties = ASTExtension.ast_properties
            clazz.children = ASTExtension.ast_children
            clazz.signature = ASTExtension.ast_signature

            # writer
            clazz.text = ASTExtension.ast_signature
            clazz.filename = "dummy.py"

            # shower
            clazz.is_implicit = True
            clazz.show_props = False
            clazz.indent = ""

    def create(self, file_path: Path) -> PythonRstNode | PythonCstNode:
        """AI: Parse the Python source file at file_path into an AST node tree."""
        atu = self.clazz.load(file_path=file_path)
        assert isinstance(atu, self.clazz)
        return atu

    def create_from_text(self, text: str, file_name: str = "snippet.py") -> PythonRstNode | PythonCstNode | ast.AST:
        """AI: Parse Python source text (attributed to file_name) into an AST node tree."""
        atu = self.clazz.load_from_text(text, file_name)
        assert isinstance(atu, self.clazz)
        return atu


class PythonPatternFactory:
    """AI: Factory for building Python AST patterns from text."""

    def __init__(self, factory: PythonFactory) -> None:
        """AI: Prepare a pattern factory for creating Python AST patterns from text."""
        self.factory = factory

    def _create(self, text: str) -> PythonPattern:
        return PythonPattern(self.factory.create_from_text(text, "pattern.py"))

    def create(self, text: str) -> PythonPattern:
        """Parse text as a Python pattern, substituting placeholder dollar syntax first."""
        text = replace_dollar(text)
        return self._create(text)

    def create_statements(self, text: str) -> Sequence[PythonPattern]:
        """AI: Parse text and return its top-level statement pattern nodes."""
        atu = self.create(text)
        return atu.children

    def create_statement(self, text: str) -> PythonPattern:
        """AI: Parse text and return its last top-level statement pattern node."""
        return self.create_statements(text)[-1]

    def create_expression(self, text: str) -> PythonPattern:
        """AI: Parse text and return the expression pattern node of its last statement."""
        my_pattern = self.create_statement(text)
        if isinstance(my_pattern.node, PythonRstNode):
            return PythonPattern(my_pattern.node.expression)
        if isinstance(my_pattern.node, PythonCstNode):
            return PythonPattern(CST_NODE_COMPARER.relevant_children(my_pattern.node)[-1])
        return PythonPattern(my_pattern.node.children[0])

    def create_decorators(self, param: str) -> PythonPattern:
        """Parse param as the decorators of a dummy function and return their pattern node.

        Raises:
            ValueError: param has several decorators, and the factory parses with PythonCstNode, which has no node for a list.

        """
        # TODO(FrancescoPezzella): return a pattern for each decorator on both node classes. On PythonRstNode the pattern stands
        #  for the whole list, so `@a` does not match in `@a` `@b` `def f(): pass`; on PythonCstNode `@a` `@b` is rejected.
        #  https://github.com/TNO/Renaissance.Py/issues/506
        function = self.create_statement(param + "\ndef test(): pass")
        if isinstance(function.node, PythonCstNode):
            decorators = next(child for child in function.children if child.parser_kind == "decorators").children
            if len(decorators) > 1:
                msg = "A pattern on PythonCstNode can have only one decorator."
                raise ValueError(msg)
            return decorators[0]
        return next(child for child in function.children if child.name == "decorator_list")

    @staticmethod
    def create_kwargs(kw_str) -> Sequence[PythonPattern]:
        """AI: Parse kw_str as call keyword arguments and return their pattern nodes."""
        call = ast.parse(f"fun({replace_dollar(kw_str)})", "kwarg_pattern.py").body[0].value
        return [PythonPattern(PythonRstNode(kwarg)) for kwarg in call.keywords]
