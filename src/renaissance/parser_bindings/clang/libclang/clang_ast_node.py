# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: ASTNode implementation backed by libclang's Python bindings."""

import sys
from functools import cache
from operator import attrgetter
from pathlib import Path
from typing import Any, override
lazy from collections.abc import Sequence

lazy import clang.native
lazy from clang.cindex import Config, Cursor, CursorKind, Index, TypeKind
lazy from clang.cindex import TranslationUnit as ClangCindexTranslationUnit

from renaissance.core.model import ASTFinder, ASTNode, ASTReference, SemanticKind
from renaissance.core.pattern import PatternKind
from renaissance.parser_bindings.clang.libclang.cpp_utils import matches_node_kind
from renaissance.parser_bindings.clang.libclang.kinds import CLANG_KIND_MAP
from renaissance.parser_bindings.clang.libclang.predicates import is_clang_compound_statement, is_clang_macro_definition
from renaissance.parser_bindings.shared import equal_in_children, equal_in_properties

EMPTY_DICT = {}
EMPTY_STR = ""
EMPTY_LIST = []

DECLARATION_EXPRESSION_PARSER_KINDS = {"DeclRefExpr", "DECL_REF_EXPR"}
IRRELEVANT_PROPS = {"comment"}
IRRELEVANT_NODES = {"comment"}


class Clangastreference:
    """AI: Represent a reference from one clang AST node to another by id."""

    def __init__(self, node_id: str, ref_kind: str, properties: dict[str, Any]) -> None:
        """AI: Represent a reference from one clang AST node to another by id."""
        self.node_id = node_id
        self.ref_kind = ref_kind
        self.properties = properties


class ClangTranslationUnit:
    """AI: Wrap a parsed clang translation unit with lazily-built reference and macro-expansion caches."""

    cache = []

    def __init__(self, clang_atu: ClangCindexTranslationUnit, file_name: str) -> None:
        """AI: Wrap a parsed clang translation unit with lazily-built reference and macro-expansion caches."""
        self.clang_atu = clang_atu
        self.file_name = file_name
        self.references_initialized = False
        # print_node_kind(clang_atu.cursor)
        self.macro_expansions = ClangTranslationUnit._collect_expansions(clang_atu)
        # references are used as a cache to store the references of a node
        # they are stored as id for lazy creation
        self._references: dict[str, list[Clangastreference]] = {}
        self._referenced_by: dict[str, list[Clangastreference]] = {}
        self._nodes: dict[str, ClangASTNode] = {}

    def lazy_create_references(self, node: ClangASTNode) -> None:
        """AI: Build the translation unit's reference cache on first use, then no-op on subsequent calls."""
        if self.references_initialized:
            return
        node.root.process(ReferenceHelper.create_references)
        self.references_initialized = True

    @staticmethod
    def _collect_expansions(
        translation_unit: ClangCindexTranslationUnit,
    ) -> set[tuple[str, int, int]]:
        result: set[tuple[str, int, int]] = set()
        for child in translation_unit.cursor.get_children():
            if child.kind.name == "MACRO_INSTANTIATION":
                result.add(
                    (
                        child.extent.start.file.name,
                        child.extent.start.offset,
                        child.extent.end.offset,
                    ),
                )
        return result


class ClangASTNode(ASTNode[Cursor, ClangTranslationUnit]):
    """AI: ASTNode implementation backed by libclang cursors."""

    @staticmethod
    def set_library_path() -> None:
        """AI: Configure libclang's native library path from the bundled clang.native package."""
        try:
            Config.set_library_path(Path(clang.native.__file__).parent)
        except Exception as e:
            print(e)

    set_library_path()
    index = Index.create()
    parse_args = [
        "-fparse-all-comments",
        "-ferror-limit=0",
        "-Xclang",
        "-detailed-preprocessing-record",
        "-fsyntax-only",
    ]

    def __init__(
        self,
        node: Cursor,
        translation_unit: ClangTranslationUnit,
        parent=None,
        start_offset: int | None = None,
        length: int | None = None,
        insert_kind: str | None = None,
    ) -> None:
        """AI: Wrap a clang cursor as an AST node within the given translation unit."""
        super().__init__(self if parent is None else parent.root)
        self.node = node
        self._children = None
        self._parent = parent
        self.translation_unit = translation_unit
        self.inserted = insert_kind is not None
        self.show_props = False
        self._filename = self._get_containing_filename()
        self._name = self._derive_name()
        # if the node has not been added to the translation unit, add it
        # a node might already be added if it is split into multiple nodes
        # an example is for base types like int, char, etc. which are split into multiple nodes
        if self.node.hash not in self.translation_unit._nodes:
            self.translation_unit._nodes[node.hash] = self
        self._offset = start_offset if start_offset is not None else self.__derive_start_offset()
        self._length = length if length is not None else self.__derive_length()
        self._kind = insert_kind if insert_kind is not None else self.__derive_kind()
        self.parser_kind = self._kind
        self.semantic_kind = CLANG_KIND_MAP.get(self.parser_kind, SemanticKind.NODE)
        self.pattern_kind = {
            "MatchOne": PatternKind.MATCH_ONE,
            "MatchAll": PatternKind.MATCH_ALL,
        }.get(self.parser_kind)
        self.indent = ""
        # TODO: TextUtils.get_indent(self.content, self._offset)
        # an fake child is introduced to handle the case where the type of a declaration is not found
        # for example in the case of a base type.
        # without the fake child pattern matching on types will be difficult
        self.__inserted_children = []
        # NOTE: clang.cindex.{TypeKind,CursorKind} assign their named members via
        # runtime attribute assignment after the class body (e.g. `TypeKind.INVALID =
        # TypeKind(0)`), so pyright cannot see them as declared class attributes from
        # this module, hence the `pyright: ignore[reportAttributeAccessIssue]` below.
        if (
            insert_kind is None
            and not self.node.location.is_in_system_header
            and self.node.kind.is_declaration()
            and self.node.type.kind != TypeKind.INVALID  # pyright: ignore[reportAttributeAccessIssue]
        ):
            loc_offset: int = self.node.location.offset
            length = len(self.node.spelling.encode(sys.getdefaultencoding()))
            insert_child = ClangASTNode(self.node, self.translation_unit, self, loc_offset, length, "DECL_LOC")
            insert_child._children = []
            self.__inserted_children.append(insert_child)
            if self.node.type.get_declaration().kind is CursorKind.NO_DECL_FOUND:  # pyright: ignore[reportAttributeAccessIssue]
                my_type = (
                    self.node.type
                    if self.node.result_type.kind == TypeKind.INVALID  # pyright: ignore[reportAttributeAccessIssue]
                    else self.node.result_type
                )
                length_ref = len(my_type.spelling.encode(sys.getdefaultencoding()))
                insert_child = ClangASTNode(
                    self.node,
                    self.translation_unit,
                    self,
                    self._offset,
                    length_ref,
                    CursorKind.TYPE_REF.name,  # pyright: ignore[reportAttributeAccessIssue]
                )
                insert_child._children = []
                self.__inserted_children.append(insert_child)

        self._children = []
        for n in self.__inserted_children:
            self._children.append(n)
        for n in self.node.get_children():
            if not is_system_macro(n) and n.kind.name != "MACRO_INSTANTIATION":
                self._children.append(ClangASTNode(ClangASTNode.remove_wrapper(n), self.translation_unit, self))

        self._properties = self._derive_properties()
        if self.parser_kind in DECLARATION_EXPRESSION_PARSER_KINDS:
            self._properties["name"] = self._name

    @property
    def kind_key(self) -> SemanticKind | str:
        """AI: Return the semantic kind, or the raw parser kind when no semantic kind applies."""
        return self.semantic_kind if self.semantic_kind is not SemanticKind.NODE else self.parser_kind

    def __eq__(self, other) -> bool:
        """AI: Return whether this node is structurally equal to `other`, ignoring irrelevant properties/children."""
        return (
            isinstance(other, type(self))
            and self.kind_key == other.kind_key
            and equal_in_properties(self.properties, other.properties, lambda name: name not in IRRELEVANT_PROPS)
            and equal_in_children(self.children, other.children, lambda child: child.parser_kind not in IRRELEVANT_NODES)
        )

    def __hash__(self) -> int:
        """AI: Return a hash based on the node's kind key and properties."""
        return hash((self.kind_key, frozenset(self.properties.items())))

    @override
    @staticmethod
    def load(file_path: Path, extra_args: Sequence[str], working_dir: Path) -> ClangASTNode:
        args = [*extra_args, *ClangASTNode.parse_args]
        translation_unit: ClangCindexTranslationUnit = ClangASTNode.index.parse(working_dir / file_path, args=args[3:])
        ClangASTNode.check_diagnostics(translation_unit, file_path.name)
        root_node = ClangASTNode(
            translation_unit.cursor,
            ClangTranslationUnit(translation_unit, file_name=str(file_path)),
            None,
        )
        return root_node

    @override
    @staticmethod
    def load_from_text(
        text: str,
        file_name: str,
        extra_args: Sequence[str] = None,
        working_dir: Path = None,
    ) -> ClangASTNode:
        # Convert file_content to bytes
        # TODO: see docs/developer/architecture/position_consistency.md - clang decides the encoding, not the host.
        file_content_bytes = text.encode(sys.getfilesystemencoding())
        # add to cache to avoid reading the file again
        ASTNode.cache[file_name] = file_content_bytes
        args = [*ClangASTNode.parse_args, *extra_args] if extra_args is not None else [*ClangASTNode.parse_args]
        translation_unit: ClangCindexTranslationUnit = ClangASTNode.index.parse(file_name, unsaved_files=[(file_name, text)], args=args)
        ClangASTNode.check_diagnostics(translation_unit, file_name)
        try:
            root_node = ClangASTNode(
                translation_unit.cursor,
                ClangTranslationUnit(translation_unit, file_name=str(file_name)),
                None,
            )
        except Exception as e:
            print(e)
            raise e
        ClangASTNode.check_diagnostics(translation_unit, file_name)
        return root_node

    @staticmethod
    def check_diagnostics(translation_unit: ClangCindexTranslationUnit, file_name: str) -> None:
        """AI: Raise an Exception if the translation unit's diagnostics contain any errors."""
        has_error = False
        errors = ""
        for d in translation_unit.diagnostics:
            if d.severity >= 3:
                has_error = True
                errors += f"{d.severity}: {d.spelling} at {d.location}\n"
            print(f"{d.severity}: {d.spelling} at {d.location}")
        if has_error:
            raise Exception(f"Error parsing: {file_name} \n+ errors: {errors}")

    def _derive_name(self) -> str:
        try:
            # NOTE: see the clang.cindex enum note near __init__ above.
            if self.node.type.kind == TypeKind.RECORD:  # pyright: ignore[reportAttributeAccessIssue]
                return self.node.type.spelling
        except Exception as e:
            print(e)
        try:
            return self.node.spelling
        except Exception as e:
            print(e)
        return EMPTY_STR

    def _get_containing_filename(self) -> str:
        if self is self.root:
            return self.translation_unit.clang_atu.spelling
        try:
            return self.node.location.file.name
        except Exception:
            return EMPTY_STR

    @override
    @property
    def extended_end_offset(self) -> int:
        try:
            end_offset = self._offset + self._length
            if (
                (not self._is_statement_or_declaration())
                and (
                    self.parent and (is_clang_compound_statement(self.parent) or self.parent.semantic_kind is SemanticKind.TRANSLATION_UNIT)
                )
                and not is_clang_macro_definition(self)
            ):
                content = self.root.binary_file_content()
                while end_offset < len(content) and content[end_offset - 1] not in b";":
                    end_offset += 1
            return end_offset
        except Exception:
            return 0

    def _is_statement_or_declaration(self):
        return self.semantic_kind in {
            SemanticKind.STATEMENT,
            SemanticKind.DECLARATION,
            SemanticKind.DEFINITION,
            SemanticKind.FUNCTION,
            SemanticKind.CLASS,
            SemanticKind.CONDITIONAL,
            SemanticKind.LOOP,
            SemanticKind.RETURN,
            SemanticKind.IMPORT,
            SemanticKind.TRANSLATION_UNIT,
        }

    @override
    def matches_kind(self, node: ASTNode[Cursor, ClangTranslationUnit]) -> bool:
        return matches_node_kind(self, node)

    def _derive_properties(self) -> dict[str, int | str]:
        result = {}
        offsets = (self.filename, self.offset, self.end_offset)
        if offsets in self.translation_unit.macro_expansions:
            result["macro_expansion"] = self.text

        if self.semantic_kind is SemanticKind.BINARY_OPERATION:
            # TODO remove below code after clang release that supports the getOpCode() statement
            children = self.children
            start_offset = children[0].offset + children[0].length
            end_offset = children[1].offset
            operator = self.content(start_offset, end_offset)
            result["operator"] = operator.strip()
            # next statement works in C++ but not in Python (yet) will be released later
            # result['operator'] =  self.node.getOpCode()
        elif self.semantic_kind is SemanticKind.UNARY_OPERATION:
            # TODO remove below code after clang release that supports the getOpCode() statement
            child = self.children[0]
            # list all attributes of self.node excluding the once starting with _

            if child.offset > self.offset:
                start_offset = self.offset
                end_offset = child.offset
                prefix_operator = True
            else:
                start_offset = child.offset + child.length
                end_offset = self.offset + self.length
                prefix_operator = False

            operator = self.content(start_offset, end_offset)
            result["operator"] = operator.strip()
            result["prefixOperator"] = prefix_operator
            # next statement works in C++ but not in Python (yet) will be released later
            # result['operator'] =  self.node.getOpCode()
        elif self.semantic_kind is SemanticKind.LITERAL or self.parser_kind in DECLARATION_EXPRESSION_PARSER_KINDS:
            self._add_tokens(result, "LITERAL")

        is_all = {
            attr[len("is_") :]: True
            for attr in dir(self.node)
            if attr.startswith("is_") and callable(getattr(self.node, attr)) and getattr(self.node, attr)()
        }
        result.update(is_all)
        return result

    @override
    @property
    def is_statement(self) -> bool:
        """Pretty good definition."""
        return self.parent is not None and (
            is_clang_compound_statement(self.parent) or self.parent.semantic_kind is SemanticKind.TRANSLATION_UNIT
        )

    @override
    @property
    def referenced_by(self) -> Sequence[ASTReference[ClangASTNode]]:
        self.translation_unit.lazy_create_references(self)
        node_id = self.node.hash
        ref_by = self.translation_unit._referenced_by.get(node_id, EMPTY_LIST)
        # if both the function declaration and function definition are available
        # the references are stored in the function definition,
        # but we want them to also show up in the declaration
        if len(ref_by) == 0:
            definition = self._get_function_definition()
            if definition:
                ref_by = self.translation_unit._referenced_by.get(definition.node.hash, EMPTY_LIST)
        return list(
            ASTReference(
                self.translation_unit._nodes[ref.node_id],
                ref.ref_kind,
                ref.properties,
            )
            for ref in ref_by
        )

    def _get_function_definition(self):
        # NOTE: see the clang.cindex enum note near __init__ above.
        if self.node.type.kind == TypeKind.FUNCTIONPROTO:  # pyright: ignore[reportAttributeAccessIssue]
            signature = self.node.displayname
            semantic_parent = self.node.semantic_parent.hash

            def has_body(node):
                return any(
                    c.kind == CursorKind.COMPOUND_STMT  # pyright: ignore[reportAttributeAccessIssue]
                    for c in node.node.get_children()
                )

            def is_match(node):
                if node._kind != self._kind:
                    return False
                if node.node.type.kind != TypeKind.FUNCTIONPROTO:  # pyright: ignore[reportAttributeAccessIssue]
                    return False
                if node.node.semantic_parent.hash != semantic_parent:
                    return False
                if node.node.displayname != signature:
                    return False
                return has_body(node)

            if has_body(self):
                return None
            # TODO(pjljvandelaar): find_all returns a list, which has no find_first or or_else: this raises AttributeError when reached.
            #  https://github.com/TNO/Renaissance.Py/issues/187
            body = ASTFinder.find_all(self.root, is_match).find_first().or_else(None)
            if isinstance(body, ClangASTNode):
                return body
        return None

    @override
    @property
    def references(self) -> Sequence[ASTReference[ClangASTNode]]:
        self.translation_unit.lazy_create_references(self)
        return list(
            ASTReference(
                self.translation_unit._nodes[ref.node_id],
                ref.ref_kind,
                ref.properties,
            )
            for ref in self.translation_unit._references.get(self.node.hash, EMPTY_LIST)
        )

    def _add_tokens(self, result: dict[str, str], *token_kind: str) -> None:
        for token in self.node.get_tokens():
            # find all attr of token that are of type str or int
            kind = str(token.kind).split(".")[-1]
            if kind in token_kind:
                result[kind] = token.spelling

    def __derive_start_offset(self) -> int:
        try:
            if self.node.kind.name == "MACRO_DEFINITION":
                return self.node.extent.start.offset - 8

            return self.node.extent.start.offset

        except Exception:
            return 0

    def __derive_length(self) -> int:
        try:
            if self.node.kind.name in ["VAR_DECL", "STRUCT_DECL"]:
                end_offset = self.node.extent.end.offset + 1
            elif self.node.kind.name == "MACRO_DEFINITION":
                end_offset = self.node.extent.end.offset
            else:
                end_offset = self.node.extent.end.offset
            return end_offset - self.__derive_start_offset()
        except Exception:
            return 0

    def __derive_kind(self) -> str:
        try:
            if self.node.kind.name == "MACRO_DEFINITION":
                return str(self.node.kind.name)
            if self.node.kind.name in ["UNEXPOSED_EXPR", "VAR_DECL", "DECL_REF_EXPR"]:
                if self.node.displayname.startswith("$$") and " " not in self.node.displayname:
                    return "MatchAll"
                if self.node.displayname.startswith("$") and " " not in self.node.displayname:
                    return "MatchOne"
            return str(self.node.kind.name)
        except Exception:
            return EMPTY_STR

    @staticmethod
    def remove_wrapper(cursor) -> Cursor:
        """AI: Unwrap a cursor through single-child unexposed wrapper nodes to reach the real node."""
        try:
            if ClangASTNode._is_wrapped(cursor):
                return ClangASTNode.remove_wrapper(list(cursor.children)[0])
        except Exception:
            pass
        return cursor

    @staticmethod
    def _is_reference(node) -> bool | None:
        # refactor this
        try:
            print(type(node))
            print(vars(node))
            print(dir(node))
            print(node.__dict__)
            node.__dict__["id"]
            return True
        except Exception:
            return False

    @staticmethod
    @cache
    def __is_property(key, value) -> bool:
        return callable(value) and any(key.startswith(tag) for tag in ["is_", "get"])

    @staticmethod
    def _is_wrapped(cursor) -> bool:
        return cursor.kind.is_unexposed() and len(list(cursor.children)) == 1

    @property
    def is_implicit(self):
        """AI: Return whether this node is implicitly generated (part of the translation unit)."""
        return self.is_part_of_translation_unit()


#    def get_ancestor(self, types ):
#        return get_ancestor(self, types)


SYSTEM_MACROS = {
    "linux",
    "unix",
    "_LP64",
    "_WIN32",
    "_WIN64",
    "_ISO_VOLATILE",
    "_INTEGRAL_MAX_BITS",
    "_CRT_USE_BUILTIN_OFFSETOF",
}


def is_system_macro(n):
    """AI: Return True if n is a predefined/builtin compiler or system macro that should be filtered from output."""
    return n.kind.name == "MACRO_DEFINITION" and (
        n.displayname.startswith("__")
        or n.displayname.startswith("_MS")
        or n.displayname.startswith("_M_")
        or n.displayname in SYSTEM_MACROS
    )


class ReferenceHelper:
    """AI: Static helpers that populate reference caches between clang AST nodes."""

    @staticmethod
    def create_references(ast_node: ClangASTNode) -> None:
        """AI: Populate the reference and referenced-by caches for ast_node's translation unit."""
        assert isinstance(ast_node, ClangASTNode), f"Expected ClangASTNode but got {type(ast_node)}"
        references = []
        node_id: str = ast_node.node.hash
        ast_node.translation_unit._references[node_id] = references
        ref_fields = ["referenced"]  # , 'type.get_declaration()']
        for field in ref_fields:
            try:
                element = attrgetter(field)(ast_node.node)
                if element.kind.name == "NO_DECL_FOUND":
                    continue
                ref_id = element.hash
                ref_kind = field.split(".")[0]
                properties = {k: p for k, p in element.__dict__.items() if not k.startswith("_") and k != "hash"}
                if node_id == ref_id:
                    return
                reference = Clangastreference(ref_id, ref_kind, properties)
                referenced_by = Clangastreference(
                    node_id,
                    ref_kind,
                    {k: p for k, p in ast_node.node.__dict__.items() if k != "hash"},
                )
                try:
                    ast_node.translation_unit._referenced_by[ref_id].append(referenced_by)
                except Exception:
                    ast_node.translation_unit._referenced_by[ref_id] = [referenced_by]
                references.append(reference)
            except Exception:
                pass
