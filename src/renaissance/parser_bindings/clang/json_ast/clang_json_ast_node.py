# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: ASTNode implementation backed by Clang's JSON AST dump output."""

# create a class that inherits syntax tree ASTNode

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import warnings
from functools import cache
from importlib.metadata import version
from pathlib import Path
from typing import Any, Self, override
lazy from collections.abc import Sequence

from renaissance.core.model import ASTNode, ASTReference, SemanticKind
from renaissance.core.pattern import PatternKind
from renaissance.parser_bindings.clang.libclang.cpp_utils import CPPUtils, matches_node_kind
from renaissance.parser_bindings.clang.libclang.kinds import CLANG_KIND_MAP
from renaissance.parser_bindings.clang.libclang.predicates import (
    is_clang_declaration_reference,
    is_clang_kind,
)
from renaissance.parser_bindings.shared import equal_in_children, equal_in_properties

EMPTY_DICT = {}
EMPTY_STR = ""
EMPTY_LIST: list[ClangJsonASTReference] = []
ON_NODE_ID_TAGS = ["previousDecl", "parentDeclContextId"]
ID_TAGS = [
    "id",
    "typeAliasDeclId",
    "templateDeclId",
    "templateSpecializationDeclId",
    "referencedDeclId",
    *ON_NODE_ID_TAGS,
]

STMT_PARENT_KINDS = {"CompoundStmt", "COMPOUND_STMT", "TranslationUnitDecl", "TRANSLATION_UNIT", "translation_unit"}
IRRELEVANT_PROPS = {"macro_expansion", "start_point", "end_point", "source_code", "location", "type"}
IRRELEVANT_NODE_KINDS = {"comment", "Comment", "MacroDefinition", "MACRO_DEFINITION", "FullComment"}
VERBOSE = False
COMPILER_ENV_VAR = "RENAISSANCE_CLANG"
# The libclang bindings used by ClangASTNode are pinned by this distribution, so its version is the reference.
LIBCLANG_DISTRIBUTION = "libclang-ng"
COMPILER_HINT = (
    f"Install LLVM and put clang (clang++ for C++) on PATH, set the {COMPILER_ENV_VAR} environment variable, "
    f"or call ClangJsonASTNode.set_compiler_path()."
)


@cache
def verify_compiler(compiler: str) -> None:
    """AI: Check the clang driver runs and warn when its major version differs from the pinned libclang version."""
    arguments = [compiler, "--version"]
    try:
        result = subprocess.run(arguments, capture_output=True, text=True, check=False)  # noqa: S603 (the compiler comes from the configuration, not from parsed input)
    except OSError as error:
        message = f"The clang driver {compiler} cannot be executed. {COMPILER_HINT}"
        raise FileNotFoundError(message) from error
    found = re.search(r"clang version (\d+)", result.stdout)
    pinned = version(LIBCLANG_DISTRIBUTION).split(".")[0]
    if found and found.group(1) != pinned:
        message = f"{compiler} is LLVM {found.group(1)} while libclang is pinned to LLVM {pinned}; the ASTs may differ."
        warnings.warn(message, stacklevel=2)


def resolve_compiler(file_path: Path) -> str:
    """AI: Return the clang driver to invoke: the pinned path, the environment override, or the one found on PATH."""
    name = "clang++" if file_path.suffix == ".cpp" else "clang"
    compiler = ClangJsonASTNode.compiler_path or os.environ.get(COMPILER_ENV_VAR) or shutil.which(name)
    if compiler is None:
        message = f"No clang driver found. {COMPILER_HINT}"
        raise FileNotFoundError(message)
    verify_compiler(compiler)
    return compiler


class ClangJsonASTReference:
    """AI: Represent a reference from one clang-json AST node to another by id."""

    def __init__(self, node_id: str, ref_kind: str, properties: dict[str, Any]) -> None:
        """AI: Represent a reference from one clang-json AST node to another by id."""
        self.node_id = node_id
        self.ref_kind = ref_kind
        self.properties = properties


class ClangJsonTranslationUnit:
    """AI: Wrap a parsed clang JSON AST dump with lazily-built reference caches."""

    def __init__(self, json_root: dict[str, Any], file_name: str) -> None:
        """AI: Wrap a parsed clang JSON AST dump with lazily-built reference caches."""
        self.json_root = json_root
        self.filename = file_name
        self.references_initialized = False
        # references are used as a cache to store the references of a node
        # they are stored as id for lazy creation
        self._references: dict[str, list[ClangJsonASTReference]] = {}
        self._referenced_by: dict[str, list[ClangJsonASTReference]] = {}
        self._nodes: dict[str, ClangJsonASTNode] = {}

    def lazy_create_references(self, node: ClangJsonASTNode) -> None:
        """AI: Build the translation unit's reference and record-reference caches on first use."""
        # TODO: Do I correctly assume that the usage of this function must be synchronized?
        if self.references_initialized:
            return
        node.root.process(ReferenceHelper.create_references)
        node.root.process(ReferenceHelper.add_record_references)
        self.references_initialized = True


class ClangJsonASTNode(ASTNode[dict[str, Any], ClangJsonTranslationUnit]):
    """AI: ASTNode implementation backed by clang's JSON AST dump format."""

    parse_args = [
        "-fparse-all-comments",
        "-ferror-limit=0",
        "-Xclang",
        "-ast-dump=json",
        "-fsyntax-only",
    ]
    compiler_path: str | None = None

    @staticmethod
    def set_compiler_path(path: str | Path | None) -> None:
        """AI: Pin the clang driver used for the JSON AST dump; pass None to fall back to the environment."""
        ClangJsonASTNode.compiler_path = str(path) if path else None

    def __init__(
        self,
        node: dict[str, Any],
        translation_unit: ClangJsonTranslationUnit,
        parent: Self | None = None,
        start_offset: int | None = None,
        length: int | None = None,
        insert_kind: str | None = None,
        insert_name: str | None = None,
    ) -> None:
        """AI: Wrap a clang JSON AST dict node as an AST node within the given translation unit."""
        super().__init__(self if parent is None else parent.root)
        self.node = node
        self._children: Sequence[ClangJsonASTNode] | None = None
        self._parent = parent
        self.translation_unit = translation_unit
        self._filename = translation_unit.filename
        self.inserted = insert_kind is not None
        self.show_props = False
        # if the node has not been added to the translation unit, add it
        # a node might already be added if it is split into multiple nodes
        # an example is for base types like int, char, etc. which are split into multiple nodes
        if "id" in node and self.translation_unit._nodes.get(node["id"]) is None:
            self.translation_unit._nodes[node["id"]] = self
        self._offset = start_offset if start_offset is not None else self.__derive_start_offset()
        self._end_offset = self._offset + length if length is not None else self.__derive_end_offset()
        self._length = self._end_offset - self._offset
        self._kind = insert_kind if insert_kind is not None else self.__derive_kind()
        self.parser_kind = self._kind
        self.semantic_kind = CLANG_KIND_MAP.get(self.parser_kind, SemanticKind.NODE)
        self.pattern_kind = {
            "MatchOne": PatternKind.MATCH_ONE,
            "MatchAll": PatternKind.MATCH_ALL,
        }.get(self.parser_kind)
        self._name = insert_name if insert_name is not None else self._derive_name()
        # a fake child is introduced to handle the case where the type of declaration is not found
        # for example in the case of a base type.
        # without the fake child pattern matching on types will be difficult
        self.__inserted_children: list[ClangJsonASTNode] = []
        node_type = self.node.get("type")
        if insert_kind is None and node_type and not self.node.get("implicit") and re.fullmatch("(Var|Function|CxxMethod)Decl", self._kind):
            declared_type = node_type["qualType"].replace("(", "").replace(")", "").strip()
            if self.node.get("loc"):
                loc = self.node["loc"]
                offset = loc["offset"] if loc.get("offset") else self._get(["loc", "expansionLoc", "offset"], 0)
                tok_len = loc["tokLen"] if loc.get("tokLen") else self._get(["loc", "expansionLoc", "tokLen"], 0)
                if tok_len != 0:
                    insert_child = ClangJsonASTNode(
                        self.node,
                        self.translation_unit,
                        self,
                        offset,
                        tok_len,
                        "DeclLoc",
                    )
                    insert_child._children = []
                    self.__inserted_children.append(insert_child)
            if "TypeRef" not in [inner["kind"] for inner in self.node.get("inner", [])]:
                # deep clone the type node and remove the parentheses
                base_type = node_type.get("desugaredQualType", declared_type).replace("(", "").replace(")", "").strip()
                if base_type in CPPUtils.RESERVED_KEYWORDS:
                    length_ref = len(declared_type.encode(sys.getdefaultencoding()))
                    insert_child = ClangJsonASTNode(
                        self.node,
                        self.translation_unit,
                        self,
                        self._offset,
                        length_ref,
                        "TypeRef",
                        declared_type,
                    )
                    insert_child._children = []
                    self.__inserted_children.append(insert_child)
            # add the declaration as node
            # deep clone the type node and remove the parentheses
        elif is_clang_declaration_reference(self):
            if self.name.startswith("$$"):
                self._kind = "MatchAll"
                self.pattern_kind = PatternKind.MATCH_ALL
            elif self.name.startswith("$"):
                self._kind = "MatchOne"
                self.pattern_kind = PatternKind.MATCH_ONE
        self._children = self.__inserted_children + [
            ClangJsonASTNode(
                ClangJsonASTNode._remove_wrapper(n),
                translation_unit=self.translation_unit,
                parent=self,
            )
            for n in self.node.get("inner", [])
            if not n.get("isImplicit", False)
        ]
        self._children = [n for n in self._children if n.parser_kind not in IRRELEVANT_NODE_KINDS]

    def __eq__(self, other) -> bool:
        """AI: Return whether this node is structurally equal to `other`, ignoring irrelevant properties/children."""
        return (
            isinstance(other, type(self))
            and self.kind == other.kind
            and equal_in_properties(self.properties, other.properties, lambda name: name not in IRRELEVANT_PROPS)
            and equal_in_children(self.children, other.children, lambda child: child.parser_kind not in IRRELEVANT_NODE_KINDS)
        )

    @override
    @staticmethod
    def load(
        file_path: Path,
        extra_args: Sequence[str],
        working_dir: Path,
        code: str | None = None,
    ) -> Self:
        # in a shell process compile the file_path with clang compiler
        try:
            # remove the compiler name if it is the first argument
            if len(extra_args) > 0 and re.prefixmatch(r".*(g\+\+|gcc|cl\.exe).*", extra_args[0]):
                extra_args = extra_args[1:]
            # add clang compiler if it is not in the arguments
            if len(extra_args) == 0 or "clang" not in extra_args[0]:
                extra_args = [resolve_compiler(file_path), *extra_args]

            command = [*extra_args, *ClangJsonASTNode.parse_args]
            if code:
                if str(file_path) in command:
                    command.remove(str(file_path))
                compile_flag = "-xc++" if file_path.suffix == ".cpp" else "-xc"
                if compile_flag not in command:
                    command.append(compile_flag)
                if "-" not in command:
                    command.append("-")
                # command.append('-main-file-name=' + str(file_path))
                result = subprocess.run(
                    command,
                    input=code,
                    capture_output=True,
                    text=True,
                    cwd=working_dir,
                )
                length = len(code)
            else:
                if str(file_path) not in command:
                    command.append(str(file_path))
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    cwd=working_dir,
                )
                length = Path(working_dir / file_path).stat().st_size
            json_dump = result.stdout.replace("<stdin>", str(file_path))
            error = result.stderr

            if VERBOSE:
                temp_dir = tempfile.gettempdir()
                temp_file_name = Path(temp_dir) / (file_path.name + ".ast.json")
                with temp_file_name.open("w") as std_out_file:
                    print("result stored in " + str(temp_file_name))
                    std_out_file.write(json_dump)
            print(error, file=sys.stderr)
            json_atu = json.loads(json_dump)
            atu = ClangJsonASTNode(
                json_atu,
                translation_unit=ClangJsonTranslationUnit(json_atu, file_name=str(file_path)),
                length=length,
            )
            if code:
                # TODO: see docs/developer/architecture/position_consistency.md - clang decides the encoding, not the host.
                atu.cache[str(file_path)] = code.encode(sys.getfilesystemencoding())
            else:
                with Path(working_dir / file_path).open("rb") as f:
                    atu.cache[str(file_path)] = f.read()
            # cache the result of the temp file before deleting it
            atu.content(0, 0)
            return atu

        except Exception as e:
            print("Call to clang failed. Did you install clang?, is it on the env path?")
            raise e

    @override
    @staticmethod
    def load_from_text(text: str, file_name: str, extra_args: Sequence[str], working_dir: Path) -> Self:
        return ClangJsonASTNode.load(Path(file_name), extra_args, working_dir, code=text)

    @cache
    def _get_containing_filename(self) -> str:
        if self.node.get("isImplicit", False):
            return ""
        if self.node.get("implicit", False):
            return ""
        if not self.parent:
            return self.translation_unit.file_name
        # return the file name of the node if it exists else return the file name of the parent node
        containing_file = self._get(["loc", "file"], EMPTY_STR)
        if containing_file:
            return containing_file
        included_file = self._get(["loc", "includedFrom", "file"], "")
        if included_file:  # included but no file location is provided in the node so we don't know the file name
            return ""
        included_file = self._get(["loc", "spellingLoc", "includedFrom", "file"], "")
        if included_file:  # included but no file location is provided in the node so we don't know the file name
            return ""
        # not included and no file location so it is the same as the parent
        if self.parent:
            return self.parent.filename
        return EMPTY_STR

    @override
    @property
    def extended_end_offset(self) -> int:
        try:
            # TODO: Do I correctly assume this is for Expression Statements like
            end_offset = self._end_offset
            # "f(x,y);" and "a = f(3);" that are according to clang NOT statements,
            # but expressions (without the semicolon)
            if (not self._is_statement_or_declaration()) and (self.parent and self.parent.parser_kind in STMT_PARENT_KINDS):
                content = self.root.binary_file_content()
                while (
                    end_offset < len(content) and content[end_offset - 1] not in b";"
                ):  # Why use 'in' when list has one element, i.e. ';'?
                    end_offset += 1
            return end_offset
        except Exception:
            return 0

    def _is_statement_or_declaration(self):
        return re.prefixmatch("(?i).*(Stmt|Decl)", self.kind)
        return self.semantic_kind in {SemanticKind.STATEMENT, SemanticKind.DECLARATION, SemanticKind.DEFINITION}

    # TODO: can @property work here given matches_kind takes a required node argument?
    @override
    @property
    def matches_kind(self, node: ASTNode[dict[str, Any], ClangJsonTranslationUnit]) -> bool:
        return matches_node_kind(self, node)

    @override
    @property
    def properties(self) -> dict[str, Any]:
        # get all the attributes of self.node except the inner  nodes, id, location, range, kind and name and
        # all reference nodes (that is children with 'id)
        properties = {
            k: ClangJsonASTNode._remove_ids(v)
            for k, v in self.node.items()
            # TODO(pjljvandelaar): reference values are never filtered out, see the explanation below.
            # https://github.com/TNO/Renaissance.Py/issues/414
            #  `_is_reference(v) is not None` is always True since `_is_reference` returns a bool. Probably intended
            #  `not _is_reference(v)`; when fixing, consider moving this use-case-specific filtering (also
            #  `_remove_ids`) to a policy such as `relevant_properties`.
            if ClangJsonASTNode.__is_property(k) and ClangJsonASTNode._is_reference(v) is not None
        }
        if self._get(["range", "end", "expansionLoc", "offset"], -1) != -1:  # dealing with a macro expansion
            properties["macro_expansion"] = self.text
        # matching name through props
        if is_clang_declaration_reference(self):
            properties["name"] = self.name

        return properties

    @override
    @property
    def referenced_by(self) -> Sequence[ASTReference[ClangJsonASTNode]]:
        if self.inserted:
            return []
        self.translation_unit.lazy_create_references(self)
        ref_by = self.translation_unit._referenced_by.get(self.node["id"], EMPTY_LIST)
        definition_node_id = self._get_function_definition()
        if definition_node_id:
            # try to find the definition which might have references
            ref_by += self.translation_unit._referenced_by.get(definition_node_id, EMPTY_LIST)
        return [
            ASTReference(self.translation_unit._nodes[ref.node_id], ref.ref_kind, ref.properties)
            for ref in ref_by
            if ref.node_id != self.node["id"]
        ]

    def _get_function_definition(self):
        refs = self.translation_unit._referenced_by.get(self.node["id"], EMPTY_LIST)
        for ref in refs:
            if ref.ref_kind == "previousDecl":
                return ref.node_id
        return None

    @override
    @property
    def references(self) -> list[ASTReference[ClangJsonASTNode]]:
        if self.inserted:
            return []
        self.translation_unit.lazy_create_references(self)

        refs = self.translation_unit._references.get(self.node["id"], EMPTY_LIST)
        definition_node_id = self._get_function_definition()
        # TODO: also class definitions, type definitions, ...
        if definition_node_id:
            # try to find the definition which might have references
            refs += self.translation_unit._references.get(definition_node_id, EMPTY_LIST)
        # remove duplicates
        refs = list({ref.node_id: ref for ref in refs}.values())

        return [
            ASTReference(self.translation_unit._nodes[ref.node_id], ref.ref_kind, ref.properties)
            for ref in refs
            if ref.node_id != self.node["id"]
        ]

    @override
    @property
    def is_statement(self) -> bool:
        return (
            self.parent is not None and self.parent.parser_kind in STMT_PARENT_KINDS
        )  # TODO: Why look at the kind of your parent and not at your own kind?

    def _derive_name(self) -> str:
        name = self.node.get("name")
        if name:
            return name
        kind = self.node.get("kind")
        decl_ref_name_path = ["referencedDecl", "name"]
        if kind == "CallExpr":
            # equalize with libclang
            decl_ref_child = [inner["kind"] for inner in self.node.get("inner", []) if inner.get("kind") == "DeclRefExpr"]
            if decl_ref_child:
                return self._get_property(decl_ref_child[0], decl_ref_name_path, default=EMPTY_STR)
        if kind == "DeclRefExpr":
            return self._get(decl_ref_name_path, default=EMPTY_STR)
        if kind == "StringLiteral":
            return self._get(["value"], default=EMPTY_STR)
        return self.node.get("name", EMPTY_STR)

    def __derive_start_offset(self) -> int:
        offset = self._get(["range", "begin", "offset"], default=-1)
        if offset == -1:
            # we might be dealing with a macro in that case use the expansion location
            offset = self._get(["range", "begin", "expansionLoc", "offset"], default=0)
        return offset

    def __derive_end_offset(self) -> int:
        if self.__derive_kind() == "TranslationUnitDecl":
            return len(self.binary_file_content(self.filename))
        offset = self._get(["range", "end", "offset"], default=-1)
        tok_len = self._get(["range", "end", "tokLen"], default=-1)
        if offset == -1:
            # we might be dealing with a macro in that case use the expansion location
            offset = self._get(["range", "end", "expansionLoc", "offset"], default=0)
            tok_len = self._get(["range", "end", "expansionLoc", "tokLen"], default=0)

        return offset + tok_len

    def __derive_kind(self) -> str:
        return self.node.get("kind", EMPTY_STR)

    @staticmethod
    def _remove_wrapper(node) -> dict[str, Any]:
        try:
            if ClangJsonASTNode._is_wrapped(node):
                return ClangJsonASTNode._remove_wrapper(list(node["inner"])[0])
        except Exception:
            pass
        return node

    @staticmethod
    def _remove_ids(json_node) -> Any:  # noqa: ANN401 (passes non-dict JSON values through unchanged, so the type is the caller's)
        if not isinstance(json_node, dict):
            return json_node
        return {k: v for k, v in json_node.items() if k not in ID_TAGS}

    @staticmethod
    def _is_reference(json_node) -> bool:
        return len(ReferenceHelper._get_reference_ids(json_node)) > 0

    @staticmethod
    @cache
    def __is_property(key) -> bool:
        return key not in [
            "id",
            "inner",
            "loc",
            "range",
            "kind",
            "name",
            "isUsed",
            "isReferenced",
            "referencedDecl",
            "mangledName",
            *ON_NODE_ID_TAGS,
        ]

    @staticmethod
    def _is_wrapped(node) -> bool:
        """Check if a node is wrapped.

        A node is considered wrapped if it meets the following conditions:
        1. The node does not have an 'id' or its 'kind' starts with "Implicit".
        2. The node has exactly one inner node.
        """
        return (not node.get("id") or node["kind"].startswith("Implicit")) and len(list(node["inner"])) == 1

    def _get[T](self, path: Sequence[str], default: T) -> T:
        return self._get_property(self.node, path, default)

    @staticmethod
    def _get_property[T](target: dict[str, Any], path: Sequence[str], default: T) -> T:
        assert default is not None, "default value must be provided"
        try:
            for p in path:
                target = target[p]
                # TODO: Is this code really correct when path contains multiple strings?
                # Doesn't target become an Any, and hence might not support __get_item__ any more?
            return target if isinstance(target, type(default)) else default
        except Exception:
            return default

    @property
    def is_implicit(self) -> None:
        """AI: Return whether this node is implicitly generated (part of the translation unit)."""
        self.is_part_of_translation_unit()


class ReferenceHelper:
    """AI: Static helpers that populate reference caches between clang-json AST nodes."""

    @staticmethod
    def create_references(ast_node: ClangJsonASTNode) -> None:
        """AI: Populate the reference and referenced-by caches for ast_node's translation unit."""
        assert isinstance(ast_node, ClangJsonASTNode), (
            f"Expected ClangJsonASTNode but got {type(ast_node)}"
        )  # TODO: still needed when using type hints?
        if ast_node.inserted:
            return
        references = []
        node_id = ast_node.node["id"]
        ast_node.translation_unit._references[node_id] = references
        refs = {k: v for k, v in ast_node.node.items() if not ReferenceHelper._is_child_node(k) and ClangJsonASTNode._is_reference(v)}
        for k in [k for k in ast_node.node if k in ON_NODE_ID_TAGS]:
            refs[k] = ast_node.node
            # add the node if it contains a reference for example in case of previousDecl

        # to make clang json compatible with clang python, we add the reference of the DeclRefExpr child to the CallExpr
        if ast_node.semantic_kind is SemanticKind.CALL:
            for n in ast_node.children:
                if is_clang_declaration_reference(n):
                    ref_child = {
                        k: v for k, v in n.node.items() if not ReferenceHelper._is_child_node(k) and ClangJsonASTNode._is_reference(v)
                    }
                    refs.update(ref_child)

        for kind, ref in refs.items():
            for ref_id in ReferenceHelper._get_reference_ids(ref):
                if ref_id == node_id:
                    continue
                properties = {k: p for k, p in ref.items() if k != ref_id} if ref != ast_node.node else EMPTY_DICT
                reference = ClangJsonASTReference(ref_id, kind, properties)
                referenced_by = ClangJsonASTReference(node_id, kind, properties)
                try:
                    ast_node.translation_unit._referenced_by[ref_id].append(referenced_by)
                except Exception:
                    ast_node.translation_unit._referenced_by[ref_id] = [referenced_by]
                references.append(reference)

    @staticmethod
    def add_record_references(ast_node: ClangJsonASTNode) -> None:
        """JSON does not contain direct references between classes and their base classes.

        Hence these references are created in this method.

        This method checks if the given AST node is of kind 'CXXRecordDecl' and has a tag 'class'.
        If so, it processes the base classes of the node and creates references for them.

        Args:
            ast_node (ClangJsonASTNode): The AST node to process.

        Raises:
            AssertionError: If the provided ast_node is not an instance of ClangJsonASTNode.

        """
        assert isinstance(ast_node, ClangJsonASTNode), (
            f"Expected ClangJsonASTNode but got {type(ast_node)}"
        )  # TODO: still needed when using type hints?
        if ast_node.inserted:
            return

        bases = ast_node._get(["bases"], [])
        if not bases:
            bases = [ast_node.node] if ast_node.node.get("type") else None
        if not bases:
            return
        node_id = ast_node.node["id"]
        for base in bases:
            ref_ids = ReferenceHelper._get_record_decl(ast_node, base)
            for kind, ref_id in ref_ids:
                properties = {k: p for k, p in base.items() if k != "type"}
                reference = ClangJsonASTReference(ref_id, kind, properties)
                referenced_by = ClangJsonASTReference(node_id, kind, properties)
                try:
                    ast_node.translation_unit._referenced_by[ref_id].append(referenced_by)
                except Exception:
                    ast_node.translation_unit._referenced_by[ref_id] = [referenced_by]
                try:
                    ast_node.translation_unit._references[node_id].append(reference)
                except Exception:
                    ast_node.translation_unit._references[node_id] = [reference]

    @staticmethod
    def _get_record_decl(ast_node, base) -> Sequence[str]:
        try:
            tp = base["type"]
            if "desugaredQualType" in tp and "::" in tp["desugaredQualType"]:
                # split desugaredQualType to derive the parent namespaces
                namespaces = tp["desugaredQualType"].split("::")[:-1][::-1]
            else:
                namespaces = []
            qual_type = tp["qualType"]
            node_ids = []
            ctor_type = EMPTY_STR
            if is_clang_kind(ast_node, "CXXConstructExpr", "CXX_CONSTRUCT_EXPR"):
                ctor_type = ast_node._get(["ctorType", "qualType"], EMPTY_STR)

            for node_id, node in ast_node.translation_unit._nodes.items():
                if node.semantic_kind is SemanticKind.CLASS and node.name == qual_type:
                    parent = node.parent
                    matches = True
                    for ns in namespaces:
                        if ns != parent.name or not is_clang_kind(parent, "NamespaceDecl", "NAMESPACE_DECL"):
                            matches = False
                        parent = parent.parent
                    if matches:
                        node_ids.append((node.parser_kind, node_id))
                if ctor_type != EMPTY_STR and is_clang_kind(node, "CXXConstructorDecl", "CXX_CONSTRUCTOR"):
                    # link all matching
                    matches = node._get(["type", "qualType"], EMPTY_STR) == ctor_type
                    if matches:
                        node_ids.append((node.parser_kind, node_id))
            return node_ids
        except Exception:
            pass
        return []

    @staticmethod
    def _get_reference_ids(json_node) -> list[Any]:
        result = []
        if not isinstance(json_node, dict):
            return result
        for key in ID_TAGS:
            value = json_node.get(key)
            if value is not None:
                result.append(value)
        return result

    @staticmethod
    @cache
    def _is_child_node(key) -> bool:
        return key == "inner"
