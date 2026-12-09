# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: ASTNode implementation backed by Python's built-in `ast` module (the "RST" representation)."""

import ast
import io
import itertools
import sys
import textwrap
import tokenize
from pathlib import Path
from typing import Any, ClassVar, Self
lazy from collections.abc import Callable, Iterator, Sequence

from renaissance.integrations.python.ast.kinds import PYTHON_KIND_MAP, PYTHON_OPERATOR_MAP
from renaissance.integrations.python.ast.util import convert
from renaissance.syntax_tree.match_finder import find_in_list
from renaissance.syntax_tree.semantic_kind import SemanticKind
from renaissance.utils.ast_utils import (
    format_node,
    match_children,
    match_props,
    next_sibling,
    preceding_sibling,
    traverse,
)

types = ["int", "float", "str", "list", "set", "tuple", "Mapping", "dict", "Optional"]
IRRELEVANT_PROPS = {"comment"}
IRRELEVANT_NODES = {"comment"}
IMPLICIT = {"ImplicitNode"}


class ImplicitNode(ast.Name):
    """A synthetic node for a list field of a node, such as its `body` or `type_params`.

    Only the type parameters of a definition have a position: that of their brackets. Any other list has position 0.
    """

    _fields = (
        "id",
        "body",
    )

    _field_types: ClassVar[dict[str, type]] = {
        "id": str,
        "body": list,
    }

    def __init__(
        self,
        name: str,
        children: list[ast.AST | str | None] | None = None,
        position: tuple[int, int, int, int] = (0, 0, 0, 0),
    ) -> None:
        """Create the node for the list field name with children, at position (line, column, end line, end column)."""
        super().__init__(name, children or [])
        self.lineno, self.col_offset, self.end_lineno, self.end_col_offset = position


class ImportFromModule(ast.AST):
    """The module of a `from` import with its leading dots, such as `..m` in `from ..m import y`."""

    _fields = ("module", "level")
    _attributes = ("lineno", "col_offset", "end_lineno", "end_col_offset")

    def __init__(self, module: str | None, level: int, position: tuple[int, int, int, int]) -> None:
        """Set the module and level, and the position as (lineno, col_offset, end_lineno, end_col_offset)."""
        super().__init__()
        self.module = module
        self.level = level
        self.lineno, self.col_offset, self.end_lineno, self.end_col_offset = position


type _NamedNode = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.arg | ast.TypeVar | ast.ParamSpec | ast.TypeVarTuple

_NAMED_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.arg, ast.TypeVar, ast.ParamSpec, ast.TypeVarTuple)
_KEYWORDS_BEFORE_NAME = frozenset({"async", "def", "class"})

type _GenericDefinition = ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef | ast.TypeAlias

_GENERIC_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.TypeAlias)


def _node_tokens(node: ast.stmt | ast.arg | ast.type_param, lines: Sequence[bytes]) -> Iterator[tokenize.TokenInfo]:
    """Return the tokens of node in lines, the UTF-8 encoded source lines.

    Rows count from the node's first line, and columns on that row from the node's start.
    """
    first_line = node.lineno - 1
    source = b"\n".join(lines[first_line : node.end_lineno])[node.col_offset :]
    return tokenize.tokenize(io.BytesIO(source).readline)


def _token_position(node: ast.stmt | ast.arg | ast.type_param, token_line: str, row: int, column: int) -> tuple[int, int]:
    """Return the line number and byte column in the source of a (row, column) of a token of node.

    Columns count bytes, as in `ast`.
    """
    line_start = node.col_offset if row == 1 else 0
    return node.lineno - 1 + row, line_start + len(token_line[:column].encode())


def _module_position(statement: ast.ImportFrom, lines: Sequence[bytes]) -> tuple[int, int, int, int]:
    """Return the position of the tokens between `from` and `import` of statement in lines."""
    tokens = _node_tokens(statement, lines)
    next(token for token in tokens if token.type == tokenize.NAME and token.string == "from")
    module_tokens = list(itertools.takewhile(lambda token: token.string != "import", tokens))
    first, last = module_tokens[0], module_tokens[-1]
    start = _token_position(statement, first.line, *first.start)
    end = _token_position(statement, last.line, *last.end)
    return (*start, *end)


def _type_parameters_position(definition: _GenericDefinition, lines: Sequence[bytes]) -> tuple[int, int, int, int]:
    """Return the position of the brackets around the type parameters of definition in lines."""
    tokens = _node_tokens(definition, lines)
    opening = next(token for token in tokens if token.type == tokenize.OP and token.string == "[")
    closing = opening
    depth = 1
    while depth:
        closing = next(tokens)
        depth += {"[": 1, "]": -1}.get(closing.string, 0)
    start = _token_position(definition, opening.line, *opening.start)
    end = _token_position(definition, closing.line, *closing.end)
    return (*start, *end)


def _list_node(
    node: ast.AST,
    field: str,
    values: list[ast.AST | str | None],
    translation_unit: PythonRstTranslationUnit | None,
) -> ImplicitNode:
    """Return the ImplicitNode for the list field of node, which holds values.

    It is positioned on the brackets of the type parameters of a definition, and at 0 for any other list.
    """
    if field == "type_params" and values and translation_unit and isinstance(node, _GENERIC_DEFINITIONS):
        return ImplicitNode(field, values, _type_parameters_position(node, translation_unit.lines))
    return ImplicitNode(field, values)


def _name_node(node: _NamedNode, lines: Sequence[bytes] | None) -> ast.Name:
    """Return the name of node as a Name node that binds it, positioned on its token in lines.

    Node is a `def`, `class`, parameter or type parameter. The position is that of the first name token that is not
    `async`, `def` or `class`, since Python normalizes the name (`ª` becomes `a`). Without lines, the position is 0.
    """
    start = end = (0, 0)
    if lines is not None:
        tokens = _node_tokens(node, lines)
        name = next(token for token in tokens if token.type == tokenize.NAME and token.string not in _KEYWORDS_BEFORE_NAME)
        start = _token_position(node, name.line, *name.start)
        end = _token_position(node, name.line, *name.end)
    (lineno, col_offset), (end_lineno, end_col_offset) = start, end
    return ast.Name(
        node.arg if isinstance(node, ast.arg) else node.name,
        ast.Store(),
        lineno=lineno,
        col_offset=col_offset,
        end_lineno=end_lineno,
        end_col_offset=end_col_offset,
    )


def _wrapped_fields(node: ast.AST) -> tuple[str, ...]:
    """Return the fields of node that become its children or properties.

    The `module` and `level` of a `from` import are left out: they belong to its ImportFromModule child. The `name` of
    a `def`, `class` or type parameter and the `arg` of a parameter are left out: they are its first child, a Name node.
    """
    if isinstance(node, _NAMED_NODES):
        return tuple(field for field in node._fields if field not in {"name", "arg"})
    return ("names",) if isinstance(node, ast.ImportFrom) else node._fields


class PythonRSTReference:
    """AI: Represent a reference from one Python RST AST node to another by id."""

    def __repr__(self) -> str:
        """AI: Return a string identifying the referenced node id and reference kind."""
        return f"{self.node_id}:{self.ref_kind}"

    def __init__(self, node_id: str, ref_kind: str, properties: dict[str, Any]) -> None:
        """AI: Represent a reference from one Python RST AST node to another by id."""
        self.node_id = node_id
        self.ref_kind = ref_kind
        self.properties = properties


class PythonRstTranslationUnit:
    """AI: Parse Python source into a stdlib ast tree with lazily-built reference caches."""

    cache: ClassVar[dict[str, str]] = {}

    def __init__(self, content: str, file_name: str) -> None:
        """AI: Parse Python source into a stdlib ast tree with lazily-built reference caches."""
        # TODO: see docs/developer/architecture/position-consistency.md - PEP 263 declares the encoding, not the host.
        self.content = content.encode(sys.getfilesystemencoding())
        self.atu = ast.parse(content, file_name)
        self.file_name = file_name
        self.references_initialized = False
        PythonRstTranslationUnit.cache[file_name] = content
        self.lines: list[bytes] = self.content.splitlines()

        self._references: dict[str, list[PythonRSTReference]] = {}
        self._referenced_by: dict[str, list[PythonRSTReference]] = {}
        self._nodes: dict[str, PythonRstNode] = {}

    def check_diagnostics(self, *, continue_with_warning: bool = True) -> None:
        """AI: Report ast type-ignore comments, raising an Exception unless continue_with_warning is True."""
        msg = None
        errors = ""
        for d in self.atu.type_ignores:
            msg = f"type ignored: {d.tag} at {d.lineno}\n"
            errors += msg
            print(msg)
        if msg and not continue_with_warning:
            raise Exception(f"Error parsing: {self.file_name} \n+ errors: {errors}")

    def lazy_create_refers(self, node: PythonRstNode) -> None:
        """AI: Build the translation unit's reference cache on first use, then no-op on subsequent calls."""
        if self.references_initialized:
            return
        for n in traverse(node.root):
            self.create_references(n)
        self.references_initialized = True

    def add(self, node: PythonRstNode) -> None:
        """AI: Register node in the node-name lookup table, keyed by its parser-kind-specific name."""
        match node.parser_kind:
            case "Name":
                if node.name not in self._nodes and node.name not in types:
                    self._nodes[node.name] = node
            case "FunctionDef":
                if node.name not in self._nodes:
                    self._nodes[node.name] = node
            case "Call":
                if node.name not in self._nodes:
                    self._nodes[node.name] = node
            case "ClassDef":
                if node.name not in self._nodes:
                    self._nodes[node.name] = node
            case "arg":
                if node.name != "self" and node.name not in self._nodes:
                    self._nodes[node.name] = node

    def create_references(self, ast_node: PythonRstNode) -> None:
        """AI: Derive and record type, call, and inheritance references for ast_node based on its ast type."""
        match type(ast_node.node):
            case ast.arg:
                # TODO: is excluding self here intentional..?
                if ast_node.name != "self" and isinstance(ast_node.node, ast.arg) and isinstance(ast_node.node.annotation, ast.Name):
                    node_id = ast_node.name
                    ref_id = ast_node.node.annotation.id
                    ref_kind = "TypeRef"
                    self.add_reference(node_id, ref_id, ref_kind)
            case ast.FunctionDef | ast.AsyncFunctionDef:
                if isinstance(ast_node.node, (ast.FunctionDef, ast.AsyncFunctionDef)) and isinstance(ast_node.node.returns, ast.Name):
                    node_id = ast_node.name
                    ref_id = ast_node.node.returns.id
                    ref_kind = "TypeRef"
                    self.add_reference(node_id, ref_id, ref_kind)
            case ast.Assign:
                if isinstance(ast_node.node, ast.Assign):
                    for n in ast_node.node.targets:
                        if isinstance(n, ast.Name) and isinstance(ast_node.node.value, ast.Call):
                            node_id = n.id
                            func = ast_node.node.value.func
                            ref_id = func.id if isinstance(func, ast.Name) else None
                            if ref_id:
                                ref_kind = "CallRef"
                                self.add_reference(node_id, ref_id, ref_kind)
            case ast.AnnAssign:
                if isinstance(ast_node.node, ast.AnnAssign) and (
                    ast_node.node.annotation
                    and isinstance(ast_node.node.target, ast.Name)
                    and isinstance(ast_node.node.annotation, ast.Name)
                ):
                    node_id = ast_node.node.target.id
                    ref_id = ast_node.node.annotation.id
                    ref_kind = "TypeRef"
                    self.add_reference(node_id, ref_id, ref_kind)
            case ast.ClassDef:
                if isinstance(ast_node.node, ast.ClassDef):
                    node = ast_node.node
                    node_id = node.name
                    if node.bases:
                        ref_node = node.bases[0]
                        if isinstance(ref_node, ast.Name):
                            ref_id = ref_node.id
                            ref_kind = "Inherit"
                            self.add_reference(node_id, ref_id, ref_kind)
                # add functions and attributes to class

            case ast.Call:
                if isinstance(ast_node.node, ast.Call):
                    # obj.function. then obj refers to function
                    if isinstance(ast_node.node.func, ast.Attribute):
                        node_id = ast_node.name
                        ref_id = ast_node.node.func.attr
                        ref_kind = "FuncCall"
                        self.add_reference(node_id, ref_id, ref_kind)
                    # call function 'a' in function 'b', then 'b' refers to 'a'
                    container = ast_node.get_container_parent()
                    if container.parser_kind in {"FunctionDef", "AsyncFunctionDef"} and isinstance(ast_node.node.func, ast.Name):
                        node_id = container.name
                        ref_id = ast_node.node.func.id
                        ref_kind = "FuncCall"
                        self.add_reference(node_id, ref_id, ref_kind)

    def add_reference(self, node_id: str, ref_id: str, ref_kind: str) -> None:
        """AI: Record a reference from node_id to ref_id (and the corresponding referenced-by entry)."""
        properties = {}
        if node_id == ref_id:
            return
        reference = PythonRSTReference(ref_id, ref_kind, properties)
        referenced_by = PythonRSTReference(node_id, ref_kind, properties)
        if node_id in self._references:
            self._references[node_id].append(reference)
        else:
            self._references[node_id] = [reference]
        if ref_id in self._referenced_by:
            self._referenced_by[ref_id].append(referenced_by)
        else:
            self._referenced_by[ref_id] = [referenced_by]

    def get_referenced_by(self, node_id: str) -> list[PythonRSTReference]:
        """AI: Return the references pointing to node_id, resolved to their referring nodes' names."""
        refs = self._referenced_by.get(node_id, [])
        return [PythonRSTReference(self._nodes[ref.node_id].name, ref.ref_kind, ref.properties) for ref in refs]

    def get_references(self, node_id: str) -> list[PythonRSTReference]:
        """AI: Return the references that node_id points to, resolved to their target nodes' names."""
        refs = self._references.get(node_id, [])
        return [PythonRSTReference(self._nodes[ref.node_id].name, ref.ref_kind, ref.properties) for ref in refs]


class PythonRstNode:
    """AI: ASTNode implementation backed by the stdlib ast module."""

    def __init__(
        self, node: ast.AST, translation_unit: PythonRstTranslationUnit | None = None, parent: PythonRstNode | None = None
    ) -> None:
        """AI: Wrap a stdlib ast node as an AST node within the given translation unit."""
        self.root = parent.root if parent and parent.root else self
        self.node = node
        self.parent = parent
        self.translation_unit = translation_unit
        self.parser_kind = type(node).__name__
        self.semantic_kind = PYTHON_KIND_MAP.get(self.parser_kind, SemanticKind.NODE)

        self.indent = ""
        self.name: str = self._derive_name()
        self.show_props = False
        self.children: list[PythonRstNode] = []
        self.properties: dict[str, object] = {}
        self.is_implicit = self.parser_kind not in IMPLICIT
        self.offset: int = 0
        self.length: int = 0
        if translation_unit:
            self.filename = translation_unit.file_name
            self.derive_position(node, translation_unit, parent)
            self.add_node()
        self._add_name_child()
        for name in _wrapped_fields(node):
            try:
                child = getattr(node, name)
                match child:
                    case list():  # Matches any list
                        if isinstance(node, ast.Global) and name == "names" and len(child) == 1:
                            self.name = child[0]

                        if isinstance(node, (ast.Global, ast.Nonlocal)):
                            pass  # names is list[str], not AST nodes - nothing to build children from
                        elif isinstance(node, (ImplicitNode, ast.Module)) or len(node._fields) == 1:
                            # A list field can hold a bare None at a position with no value
                            # None isn't a real AST node, so it has nothing to build a child from.
                            self.children.extend(PythonRstNode(n, translation_unit, self) for n in child if n is not None)
                            if name == "body":
                                self.body = self.children
                        else:
                            self.children.append(PythonRstNode(_list_node(node, name, child, translation_unit), translation_unit, self))
                            if name in ["body", "cases"]:
                                self.body = self.children[-1].children

                    case ast.AST():
                        if name != "ctx":
                            self.children.append(PythonRstNode(child, translation_unit, self))
                            if isinstance(child, ast.expr):
                                self.expression = self.children[-1]
                    case _:
                        if name != "None":
                            self.properties[name] = child
            except AttributeError as e:
                print(e)
                continue

        self.end_offset = self.offset + self.length
        self.extended_end_offset = self.end_offset
        self.is_statement = isinstance(self.node, ast.stmt)

    @property
    def kind_key(self) -> SemanticKind | str:
        """AI: Return the semantic kind, or the raw parser kind when no semantic kind applies."""
        return self.semantic_kind if self.semantic_kind is not SemanticKind.NODE else self.parser_kind

    def __eq__(self, other: object) -> bool:
        """AI: Return whether this node is structurally equal to `other`, ignoring irrelevant properties/children."""
        return (
            isinstance(other, type(self))
            and self.kind_key == other.kind_key
            and match_props(self.properties, other.properties, IRRELEVANT_PROPS)
            and match_children(self.children, other.children, IRRELEVANT_NODES)
        )

    def __contains__(self, item: PythonRstNode | list[PythonRstNode]) -> bool:
        """AI: Return whether item(s) are found among this node's children."""
        if not isinstance(item, list):
            item = [item]
        return find_in_list(self.children, item) >= 0

    def __getitem__(self, key: int | slice) -> Any:  # noqa: ANN401 (an int key yields a node, a slice yields a list of nodes)
        """Allow indexing/slicing into node to access children.

        Usage: node[0] == node.children[0]
        """
        return self.children[key]

    def __repr__(self) -> str:
        """AI: Return the formatted node representation."""
        return format_node(self)

    @property
    def next_sibling(self) -> Self | None:
        """AI: Return the sibling node immediately following this one, or None."""
        return next_sibling(self)

    @property
    def preceding_sibling(self) -> Self | None:
        """AI: Return the sibling node immediately preceding this one, or None."""
        return preceding_sibling(self)

    def process(self, function: Callable[[PythonRstNode], None]) -> None:
        """AI: Apply function to this node and recursively to all of its descendants."""
        function(self)
        for child in self.children:
            child.process(function)

    def _add_name_child(self) -> None:
        """Add the child for a name that `ast` stores as a plain value.

        That is the ImportFromModule of a `from` import, which holds its `module` and `level`, or the Name of a `def`,
        `class`, parameter or type parameter. Without a translation unit, there is no source text, so the child's
        position is 0.
        """
        lines = self.translation_unit.lines if self.translation_unit else None
        if isinstance(self.node, ast.ImportFrom):
            position = _module_position(self.node, lines) if lines is not None else (0, 0, 0, 0)
            child: ast.AST = ImportFromModule(self.node.module, self.node.level, position)
        elif isinstance(self.node, _NAMED_NODES):
            child = _name_node(self.node, lines)
        else:
            return
        self.children.append(PythonRstNode(child, self.translation_unit, self))

    def derive_position(self, node: ast.AST, translation_unit: PythonRstTranslationUnit, parent: PythonRstNode | None) -> None:
        """AI: Compute and set this node's offset and length in the source text from its ast position attributes."""
        if node._attributes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.decorator_list:
                self.offset = convert(translation_unit.lines, node.decorator_list[0].lineno, node.decorator_list[0].col_offset) - 1
            elif parent is not None and parent.name == "decorator_list":
                # also include the @ in the decorator
                self.offset = convert(translation_unit.lines, node.lineno, node.col_offset) - 1  # type: ignore[attr-defined]
            else:
                self.offset = convert(translation_unit.lines, node.lineno, node.col_offset)  # type: ignore[attr-defined]
            # TODO(FrancescoPezzella): `content` is bytes, so `c == " "` is always False and the offset never moves, e.g.
            #  `x = 1` in `def f():\n    x = 1` keeps its offset after the indentation.
            #  https://github.com/TNO/Renaissance.Py/issues/450
            all_space = all(c == " " for c in translation_unit.content[self.offset - node.col_offset : self.offset])
            if all_space:
                self.offset = max(self.offset - node.col_offset, 0)
            self.length = convert(translation_unit.lines, node.end_lineno, node.end_col_offset) - self.offset  # type: ignore[attr-defined]
        elif isinstance(node, ast.Module) and translation_unit:
            self.offset = 0
            self.length = len(translation_unit.content)
        else:
            self.offset = 0
            self.length = 0

    @staticmethod
    def load(
        file_path: Path,  # TODO: why Path - why not FileDescriptorOrPath (the type of the file parameter of the open function)?
        extra_args: Sequence[str] | None = None,
        working_dir: Path | None = None,
    ) -> PythonRstNode:
        """AI: Parse the Python source file at file_path into a PythonRstNode tree."""
        # Keep a uniform loader signature across AST node implementations.
        # Python's AST parser does not need extra arguments or a working dir.
        _ = extra_args, working_dir
        with Path(file_path).open() as file:
            content = file.read()
            return PythonRstNode.load_from_text(content, str(file_path))

    @staticmethod
    def load_from_text(
        text: str,
        file_name: str = "test.py",
        extra_args: Sequence[str] | None = None,
        working_dir: Path | None = None,
    ) -> PythonRstNode:
        """AI: Parse Python source text into a PythonRstNode tree, attributed to file_name."""
        _ = extra_args, working_dir
        translation_unit = PythonRstTranslationUnit(text, file_name=str(file_name))
        translation_unit.check_diagnostics()
        return PythonRstNode(translation_unit.atu, translation_unit)

    def _derive_name(self) -> str:
        """Return the identifier this node defines or uses, else a fallback such as its source text or kind."""
        if (
            isinstance(
                self.node,
                (
                    ast.FunctionDef,
                    ast.AsyncFunctionDef,
                    ast.ClassDef,
                    ast.ExceptHandler,
                ),
            )
            and self.node.name
        ):
            name = self.node.name
        elif isinstance(self.node, ast.Global) and len(self.node.names) == 1:
            name = self.node.names[0]
        elif isinstance(self.node, (ast.AnnAssign, ast.AugAssign)) and isinstance(self.node.target, ast.Name):
            name = self.node.target.id
        elif isinstance(self.node, ast.Assign) and len(self.node.targets) == 1:
            target = self.node.targets[0]
            name = target.id if isinstance(target, ast.Name) else self.parser_kind
        elif isinstance(self.node, ast.Name):
            name = self.node.id
        elif isinstance(self.node, ast.arg):
            name = self.node.arg
        elif isinstance(self.node, ast.Match) and isinstance(self.node.subject, ast.Name):
            name = self.node.subject.id
        elif (isinstance(self.node, ast.Import) and len(self.node.names) == 1) or (
            isinstance(self.node, ast.ImportFrom) and len(self.node.names) == 1
        ):
            name = self.node.names[0].name
        elif isinstance(self.node, ImportFromModule):
            name = "." * self.node.level + (self.node.module or "")
        elif isinstance(self.node, (ast.Assert, ast.Break, ast.Pass, ast.Raise, ast.Continue)):
            name = ""
        elif isinstance(self.node, (ast.For, ast.AsyncFor)):
            if (
                isinstance(self.node.target, ast.Tuple)
                and len(self.node.target.elts) > 1
                and isinstance(self.node.target.elts[1], ast.Name)
            ):
                name = self.node.target.elts[1].id
            elif isinstance(self.node.target, ast.Name):
                name = self.node.target.id
            else:
                name = str(self.node.target)
        elif "body" not in self.node._fields:
            name = ast.unparse(self.node)
        elif isinstance(self.node, (ast.Module)) and self.translation_unit:
            name = self.translation_unit.file_name
        else:
            name = self.parser_kind
        return name or ""

    @property
    def type(self) -> str | None:
        """AI: Return the annotation name for an annotated assignment node, or None otherwise."""
        return self.node.annotation.id if isinstance(self.node, ast.AnnAssign) and isinstance(self.node.annotation, ast.Name) else None

    @property
    def value(self) -> object:
        """AI: Return the literal value of this node, or None if it has none."""
        if self.parser_kind == "Assert":
            return 0
        return self.node.value.value if hasattr(self.node, "value") else None

    @property
    def expr(self) -> PythonRstNode | None:
        """AI: Return the wrapped inner expression node relevant to this statement's kind, or None."""
        if (
            isinstance(self.node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Return, ast.Expr, ast.NamedExpr))
            and self.node.value is not None
        ):
            return PythonRstNode(self.node.value, self.translation_unit, self)
        if isinstance(self.node, (ast.For, ast.AsyncFor, ast.comprehension)):
            return PythonRstNode(self.node.iter, self.translation_unit, self)
        if isinstance(self.node, (ast.If, ast.While, ast.Assert)):
            return PythonRstNode(self.node.test, self.translation_unit, self)
        if isinstance(self.node, ast.Raise) and self.node.exc is not None:
            return PythonRstNode(self.node.exc, self.translation_unit, self)
        return None

    @property
    def operator(self) -> str:
        """AI: Return this node's operator symbol, or an empty string if it has none."""
        node_type = type(self.node).__name__
        op = type(self.node.op).__name__ if isinstance(self.node, (ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.AugAssign)) else ""
        return PYTHON_OPERATOR_MAP.get(node_type + op, "")

    @property
    def signature(self) -> str:
        """AI: Return the source code text of this node, prefixed with '@' for decorators."""
        # TODO: see docs/developer/architecture/position-consistency.md - decodes with the host encoding, not the adapter's.
        sig = self.binary_file_content().decode(sys.getfilesystemencoding())
        if self.parent and self.parent.name == "decorator_list" and not sig.startswith("@"):
            sig = "@" + sig
        return sig

    def binary_file_content(self) -> bytes:
        """AI: Return this node's source text as encoded bytes."""
        # TODO: see docs/developer/architecture/position-consistency.md - the unparse fallback builds a buffer no offset indexes.
        return (
            self.translation_unit.content[self.offset : self.offset + self.length]
            if self.translation_unit
            else ast.unparse(self.node).encode(sys.getfilesystemencoding())
        )

    @property
    def referenced_by(self) -> Sequence[PythonRSTReference]:
        """Return the references that point to this node, building the reference cache if needed.

        A node without a translation unit has none.
        """
        if self.translation_unit is None:
            return []
        self.translation_unit.lazy_create_refers(self)
        return self.translation_unit.get_referenced_by(self.name)

    @property
    def references(self) -> list[PythonRSTReference]:
        """Return the references that this node points to, building the reference cache if needed.

        A node without a translation unit has none.
        """
        if self.translation_unit is None:
            return []
        self.translation_unit.lazy_create_refers(self)
        return self.translation_unit.get_references(self.name)

    def add_node(self) -> None:
        """AI: Register this node in its translation unit's node-name lookup table."""
        if self.translation_unit:
            self.translation_unit.add(self)

    def get_container_parent(self) -> PythonRstNode:
        """AI: Return the nearest ancestor node that is a function, class, or module."""
        if self.parent:
            if self.parent.parser_kind in {"FunctionDef", "AsyncFunctionDef", "ClassDef", "Module"}:
                return self.parent
            return self.parent.get_container_parent()
        return self

    @property
    def text(self) -> str:
        """AI: Return this node's signature text with common leading whitespace removed."""
        return textwrap.dedent(self.signature)
