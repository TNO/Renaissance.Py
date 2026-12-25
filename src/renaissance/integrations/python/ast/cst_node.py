# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: ASTNode implementation backed by libcst's concrete syntax tree."""

import io
import itertools
import sys
from collections import defaultdict
from pathlib import Path
from typing import Self, TypeGuard
lazy from collections.abc import Sequence

import libcst
from libcst import (
    BaseCompoundStatement,
    BaseSmallStatement,
    BaseSuite,
    ClassDef,
    Colon,
    Comma,
    ConcatenatedString,
    CSTNode,
    For,
    FormattedStringExpression,
    FunctionDef,
    MaybeSentinel,
    MetadataWrapper,
    Module,
    Name,
    Param,
    ParamStar,
    SimpleStatementLine,
    SimpleString,
    Slice,
    Subscript,
    TemplatedStringExpression,
    With,
)
from libcst.metadata import Access, Assignment, CodePosition, PositionProvider, ScopeProvider, WhitespaceInclusivePositionProvider

from renaissance.integrations.python.ast.kinds import PYTHON_CST_KIND_MAP
from renaissance.syntax_tree.ast_node import ASTReference
from renaissance.syntax_tree.semantic_kind import SemanticKind
from renaissance.utils.ast_utils import next_sibling, preceding_sibling

type _Link = tuple[CSTNode, str, Access]
# A child, with the layout before and after it that it holds as children too.
type _Child = tuple[CSTNode, Sequence[CSTNode], Sequence[CSTNode]]

_STATEMENTS = (BaseSmallStatement, BaseCompoundStatement)

# The nodes that only lay out the code: two pieces of code that differ only in these are equal.
_LAYOUT = (
    libcst.BaseParenthesizableWhitespace,
    libcst.Comment,
    libcst.EmptyLine,
    libcst.LeftCurlyBrace,
    libcst.LeftParen,
    libcst.LeftSquareBracket,
    libcst.Newline,
    libcst.RightCurlyBrace,
    libcst.RightParen,
    libcst.RightSquareBracket,
    libcst.Semicolon,
    libcst.TrailingWhitespace,
)

_LITERALS = (libcst.ConcatenatedString, libcst.Float, libcst.Imaginary, libcst.Integer, libcst.SimpleString)
# The fields with a value in the code; the other plain fields of LibCST describe layout.
_VALUE_FIELDS = frozendict(
    {  # pyright: ignore[reportCallIssue] (pyright bug with frozendict arguments: https://github.com/microsoft/pyright/issues/11742)
        "Arg": "star",
        "FormattedString": "prefix",
        "FormattedStringExpression": "conversion",
        "FormattedStringText": "value",
        "Index": "star",
        "Name": "value",
        "Param": "star",
        "TemplatedString": "prefix",
        "TemplatedStringExpression": "conversion",
        "TemplatedStringText": "value",
        "TypeParam": "star",
    }
)


def _keeps_its_text(node: CSTNode) -> TypeGuard[FormattedStringExpression | TemplatedStringExpression]:
    """Return whether node is an expression whose text is in the string: one with `=` in an f-string, or any in a t-string."""
    return isinstance(node, TemplatedStringExpression) or (isinstance(node, FormattedStringExpression) and node.equal is not None)


def _is_async_statement(node: CSTNode) -> bool:
    """Return whether node is an `async def`, `async for` or `async with` statement."""
    return isinstance(node, (For, FunctionDef, With)) and node.asynchronous is not None


def _parser_kind(node: CSTNode) -> str:
    """Return the name of the type of node, or one name for the types that libcst has for the same code.

    A body on one line and an indented body are both a BaseSuite. A concatenated string without expressions, as in
    `'a' 'b'`, is a SimpleString. An `async` statement has the name that ast gives it, such as AsyncFunctionDef.
    """
    if isinstance(node, BaseSuite):
        return BaseSuite.__name__
    if isinstance(node, ConcatenatedString) and node.evaluated_value is not None:
        return SimpleString.__name__
    return f"Async{type(node).__name__}" if _is_async_statement(node) else type(node).__name__


def _is_only_index(node: PythonCstNode | None) -> bool:
    """Return whether node is the only index of a subscript; a comma after it, as in `x[a,]`, makes that index a tuple."""
    subscript = node.parent.node if node and node.parent else None
    return isinstance(subscript, Subscript) and len(subscript.slice) == 1


def _is_part_of_a_plain_string(node: PythonCstNode) -> bool:
    """Return whether node is a part of a concatenated string with a value, as in `'a' 'b'`; its value holds the parts."""
    string = node.parent.node if node.parent else None
    return isinstance(string, ConcatenatedString) and string.evaluated_value is not None


def _ends_a_slice_without_step(colon: PythonCstNode) -> bool:
    """Return whether colon is the second colon of a slice without a step, as in `x[1:2:]`."""
    slice_ = colon.parent.node if colon.parent else None
    return isinstance(slice_, Slice) and slice_.step is None and colon.node is slice_.second_colon


def is_layout(node: PythonCstNode) -> bool:
    """Return whether node only lays out the code, such as whitespace, a comment, a comma or a bracket.

    How a string without expressions is divided into parts, as in `'a' 'b'`, is layout too.
    """
    if isinstance(node.node, Comma):
        return not _is_only_index(node.parent)
    if isinstance(node.node, Colon):
        return _ends_a_slice_without_step(node)
    return isinstance(node.node, _LAYOUT) or _is_part_of_a_plain_string(node)


def _lines_unwrapped(nodes: Sequence[CSTNode]) -> list[_Child]:
    """Return nodes, each SimpleStatementLine replaced by its statements.

    The first statement of a line gets the comment lines above it, the last gets the end of the line.
    """
    children: list[_Child] = []
    for node in nodes:
        if not isinstance(node, SimpleStatementLine):
            children.append((node, (), ()))
            continue
        last = len(node.body) - 1
        for index, statement in enumerate(node.body):
            lines_before = node.leading_lines if index == 0 else ()
            line_end = (node.trailing_whitespace,) if index == last else ()
            children.append((statement, lines_before, line_end))
    return children


def _children_of(node: CSTNode) -> list[_Child]:
    """Return each child of node, with the layout before and after it that it holds as children too.

    A module or body has only its statements: the first gets the layout before it, the last the layout after it.
    """
    children = _lines_unwrapped(node.children)
    statements = [index for index, (child, _, _) in enumerate(children) if isinstance(child, _STATEMENTS)]
    if not isinstance(node, (Module, BaseSuite)) or not statements:
        return children
    first, last = statements[0], statements[-1]
    layout_before = [child for child, _, _ in children[:first]]
    layout_after = [child for child, _, _ in children[last + 1 :]]
    result = children[first : last + 1]
    statement, lines_before, line_end = result[0]
    result[0] = (statement, [*layout_before, *lines_before], line_end)
    statement, lines_before, line_end = result[-1]
    result[-1] = (statement, lines_before, [*line_end, *layout_after])
    return result


class PythonCstTranslationUnit:
    """AI: Parse Python source into a libcst tree with position lookups for AST-node wrapping."""

    def __init__(self, content: str, file_name: str) -> None:
        """AI: Parse Python source into a libcst tree with position lookups for AST-node wrapping."""
        # TODO(pjljvandelaar): see docs/developer/architecture/position-consistency.md - exposes no buffer, so the rewriter
        #  derives its own.
        #  https://github.com/TNO/Renaissance.Py/issues/153
        # TODO(FrancescoPezzella): content is to become the file's UTF-8 bytes, with every offset a UTF-8 byte offset into
        #  them (decided for AST and regular expression matching; no str). Until then content is the str decoded by load
        #  and offsets count bytes of self.encoding, the filesystem encoding, so never slice content with them (#153).
        #  https://github.com/TNO/Renaissance.Py/issues/188
        self.content = content
        self.encoding = sys.getfilesystemencoding()
        self._source = content.encode(self.encoding)
        # newline="" splits on \n, \r\n and \r only, like libcst, and keeps each line ending.
        self._lines = io.StringIO(content, newline="").readlines()
        self._line_starts = list(itertools.accumulate((len(line.encode(self.encoding)) for line in self._lines), initial=0))
        self.file_name = file_name
        self.wrapper = MetadataWrapper(libcst.parse_module(content))
        self.atu = self.wrapper.module
        self.spans = self.wrapper.resolve(PositionProvider)
        self.wrappers: dict[CSTNode, PythonCstNode] = {}
        # Kept by cst_groups.compared_children, so that it returns the same groups each time.
        self.compared_children: dict[PythonCstNode, list[PythonCstNode]] = {}
        self._uses_of: dict[CSTNode, list[_Link]] | None = None
        self._definitions_of: dict[CSTNode, list[_Link]] = {}

    def _index_references(self) -> dict[CSTNode, list[_Link]]:
        """Resolve libcst's scopes once, linking every definition to its uses; return the definition-to-uses map.

        Also fills self._definitions_of, the use-to-definitions map. Builtins, which have no defining node, are skipped.
        An annotation or type hint above a definition in the same scope is linked to it too, since it is evaluated
        lazily (PEP 563, PEP 649); a value read there at once is not.
        """
        if self._uses_of is not None:
            return self._uses_of
        uses_of: defaultdict[CSTNode, list[_Link]] = defaultdict(list)
        definitions_of: defaultdict[CSTNode, list[_Link]] = defaultdict(list)
        # TODO(FrancescoPezzella): libcst takes the capture in `case x:` for a use of x, does not normalise names, so that `a`
        #  does not refer to `class ª: ...`, and raises UnicodeEncodeError for an annotation such as `"\ud800"`.
        #  https://github.com/TNO/Renaissance.Py/issues/489
        scopes = {scope for scope in self.wrapper.resolve(ScopeProvider).values() if scope is not None}
        for scope in scopes:
            for assignment in scope.assignments:
                if not isinstance(assignment, Assignment):
                    continue
                lazy_accesses_above = {
                    access
                    for access in scope.accesses[assignment.name]
                    if not access.referents and (access.is_annotation or access.is_type_hint)
                }
                # libcst only links an access to the definitions above it in the same scope.
                for access in [*assignment.references, *lazy_accesses_above]:
                    uses_of[assignment.node].append((access.node, assignment.name, access))
                    definitions_of[access.node].append((assignment.node, assignment.name, access))
        self._uses_of = dict(uses_of)
        self._definitions_of = dict(definitions_of)
        return self._uses_of

    def _to_references(self, links: list[_Link], ref_kind: str) -> list[ASTReference[PythonCstNode]]:
        """Wrap links as references, ordered by the position of the node each points at.

        Each reference's properties hold the bound "name" and whether the use sits in an annotation ("is_annotation")
        or another type hint such as `cast("T", x)` ("is_type_hint").
        """
        references = [
            ASTReference(
                self.wrappers[node],
                ref_kind,
                {"name": name, "is_annotation": access.is_annotation, "is_type_hint": access.is_type_hint},
            )
            for node, name, access in links
            if node in self.wrappers
        ]
        return sorted(references, key=lambda reference: reference.node.offset)

    def uses_of(self, node: CSTNode) -> list[ASTReference[PythonCstNode]]:
        """Return the uses of the name(s) that node defines; empty if node defines nothing."""
        return self._to_references(self._index_references().get(node, []), "use")

    def definitions_of(self, node: CSTNode) -> list[ASTReference[PythonCstNode]]:
        """Return the definitions that node, a use of a name, resolves to; empty if node is not a resolved use."""
        self._index_references()
        return self._to_references(self._definitions_of.get(node, []), "definition")

    def _byte_offset(self, position: CodePosition) -> int:
        """Return the offset, in bytes of self.encoding, of a libcst position whose column counts characters.

        A position on the line after the last one (the end of a node that ends with the file) maps to the file's length.
        """
        line_index = position.line - 1
        if line_index >= len(self._lines):
            return self._line_starts[-1]
        return self._line_starts[line_index] + len(self._lines[line_index][: position.column].encode(self.encoding))

    def start_of(self, node: CSTNode) -> int:
        """Return the byte offset where node begins in the source text, or 0 if it has no position.

        A decorated function or class begins at its first decorator.
        """
        if isinstance(node, (ClassDef, FunctionDef)) and node.decorators:
            node = node.decorators[0]
        span = self.spans.get(node)
        return self._byte_offset(span.start) if span else 0

    def end_of(self, node: CSTNode) -> int:
        """Return the byte offset where node's code ends in the source text, or 0 if it has no position."""
        # TODO(FrancescoPezzella): remove this when libcst fixes it: the position of `b: int = 1` in `def f(b: int = 1)` is only `b`.
        #  https://github.com/Instagram/LibCST/issues/1529
        if isinstance(node, Param):
            last_part = node.default or node.annotation or node.name
            # Only these positions include the brackets around a value, as in `b=(1, 2)`.
            return self._byte_offset(self.wrapper.resolve(WhitespaceInclusivePositionProvider)[last_part].end)
        span = self.spans.get(node)
        return self._byte_offset(span.end) if span else 0

    def source_between(self, start: int, end: int) -> str:
        """Return the source code between two byte offsets."""
        return self._source[start:end].decode(self.encoding)

    def text_in_string(self, node: FormattedStringExpression | TemplatedStringExpression) -> str:
        """Return the code of node from its opening brace to its conversion, format or closing brace, as in ` x = `."""
        parts = (node.whitespace_before_expression, node.expression, node.equal, node.whitespace_after_expression)
        return "".join(self.atu.code_for_node(part) for part in parts if part is not None)

    def signature_of(self, node: CSTNode, *, keeps_comma: bool = False) -> str:
        """Return the source code of node, without the semicolon after it, or an empty string on failure.

        A comma after node is left out too, unless keeps_comma. A statement is its source text, so that it keeps its
        indentation and has no comment lines above it.
        """
        if isinstance(node, _STATEMENTS):
            return self.source_between(self.start_of(node), self.end_of(node))
        if isinstance(node, ParamStar):
            # libcst cannot write this node without its comma.
            return "*"
        if not keeps_comma and isinstance(getattr(node, "comma", None), Comma):
            node = node.with_changes(comma=MaybeSentinel.DEFAULT)
        try:
            return self.atu.code_for_node(node)
        except Exception:
            return ""


class PythonCstNode:
    """AI: ASTNode implementation backed by libcst's concrete syntax tree."""

    def __init__(
        self,
        node: CSTNode,
        translation_unit: PythonCstTranslationUnit,
        parent: PythonCstNode | None = None,
        lines_before: Sequence[CSTNode] = (),
        line_end: Sequence[CSTNode] = (),
    ) -> None:
        """Wrap node and, recursively, its children as nodes of this class within the given translation unit.

        lines_before and line_end become children too, before and after the children of node.
        """
        self.parent = parent
        self.root: PythonCstNode = parent.root if parent and parent.root else self
        self.translation_unit = translation_unit
        self.node = node
        translation_unit.wrappers[node] = self

        self.is_statement = isinstance(self.node, _STATEMENTS)
        self.parser_kind = _parser_kind(node)
        # The map has only types of libcst, and libcst has no type for an `async` statement.
        kind_in_map = type(node).__name__ if _is_async_statement(node) else self.parser_kind
        self.semantic_kind = PYTHON_CST_KIND_MAP.get(kind_in_map, SemanticKind.NODE)

        self.children: list[PythonCstNode] = [type(self)(line, translation_unit, self) for line in lines_before]
        for child, child_lines_before, child_line_end in _children_of(node):
            self.children.append(type(self)(child, translation_unit, self, child_lines_before, child_line_end))
        self.children.extend(type(self)(end, translation_unit, self) for end in line_end)

        # for shower
        self.is_implicit = True
        self.show_props = False

        # for rewriter
        self.text = self.signature

    def __str__(self) -> str:
        """AI: Return the string representation of the wrapped CST node."""
        return str(self.node)

    def __repr__(self) -> str:
        """AI: Return the repr of the wrapped CST node."""
        return repr(self.node)

    @property
    def signature(self):
        """Return the source code of this node, with the comma after it only if that makes an index a tuple."""
        return self.translation_unit.signature_of(self.node, keeps_comma=_is_only_index(self))

    @property
    def offset(self):
        """Return the offset, in bytes of translation_unit.encoding, where this node begins in the source text."""
        return self.translation_unit.start_of(self.node)

    @property
    def length(self):
        """Return the length, in bytes of translation_unit.encoding, of this node's source text."""
        return self.end_offset - self.offset

    @property
    def end_offset(self):
        """Return the offset, in bytes of translation_unit.encoding, where this node ends in the source text."""
        return self.translation_unit.end_of(self.node)

    @property
    def extended_end_offset(self) -> int:
        """Return the end offset; trailing comments are found by the rewriter, as for the RST backend."""
        return self.end_offset

    @property
    def filename(self):
        """AI: Return the source file name of this node's translation unit."""
        return self.translation_unit.file_name

    @property
    def name(self) -> str:
        """Return the identifier this node consists of or declares, or an empty string if it has none."""
        name = self.node if isinstance(self.node, Name) else getattr(self.node, "name", None)
        return name.value if isinstance(name, Name) else ""

    @property
    def properties(self) -> dict[str, object]:
        """Return the values this node has itself, without its layout.

        A number or string has its evaluated value, so `'a'` and `"a"` have equal properties. The text in an f-string or
        t-string is not evaluated; the prefix of the string tells whether it is raw. An expression has its text, spaces
        included, where the string keeps it: `f"{x = }"` and `t"{x}"`, but not `f"{x}"`.
        """
        if isinstance(self.node, _LITERALS):
            value = self.node.evaluated_value
            # A concatenation with an f-string has no value of its own.
            return {} if value is None else {"value": value}
        field = _VALUE_FIELDS.get(self.parser_kind)
        values = {field: getattr(self.node, field)} if field else {}
        if _keeps_its_text(self.node):
            values["text"] = self.translation_unit.text_in_string(self.node)
        return values

    @property
    def references(self) -> list[ASTReference[PythonCstNode]]:
        """Return the definitions this node uses, resolved with libcst's scope analysis (empty if it uses none)."""
        return self.translation_unit.definitions_of(self.node)

    @property
    def referenced_by(self) -> list[ASTReference[PythonCstNode]]:
        """Return the uses of the name(s) this node defines, resolved with libcst's scope analysis (empty if none)."""
        return self.translation_unit.uses_of(self.node)

    @property
    def next_sibling(self) -> Self | None:
        """AI: Return the sibling node immediately following this one, or None."""
        return next_sibling(self)

    @property
    def preceding_sibling(self) -> Self | None:
        """AI: Return the sibling node immediately preceding this one, or None."""
        return preceding_sibling(self)

    @classmethod
    def load(cls, file_path: Path) -> Self:
        """Parse the Python source file at file_path into a tree of nodes of this class."""
        with Path(file_path).open() as file:
            content = file.read()
            return cls.load_from_text(content, str(file_path))

    @classmethod
    def load_from_text(
        cls,
        text: str,
        file_name: str = "cst_snippet.py",
    ) -> Self:
        """Parse Python source text into a tree of nodes of this class, attributed to file_name."""
        translation_unit = PythonCstTranslationUnit(text, file_name=str(file_name))
        return cls(translation_unit.atu, translation_unit)
