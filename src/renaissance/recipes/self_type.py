# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that replaces a TypeVar that annotates `self` or `cls` by PEP 673 `Self`."""

import symtable
lazy from collections.abc import Iterator, Sequence
lazy from pathlib import Path

from renaissance.integrations.python.ast.cst_names import expression_in_string, names_used, variables
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.import_edits import IMPORT, add_future_annotations, add_type_checking_import, imports_name
from renaissance.recipes.python_refactoring import PythonRefactoring, captured
from renaissance.recipes.type_checking_to_lazy import TYPE_CHECKING_BLOCKS
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
from renaissance.utils.ast_utils import traverse

CLASS = "@$$decorators\nclass $c[$$type_parameters]($$bases, **$$keywords):\n    $$body"
_PARAMETERS = "$$params=$$defaults, *$$varargs, $$keyword_only=$$keyword_defaults, **$$kwargs"
METHODS = (
    f"def $f[$$type_parameters]($s: $t, {_PARAMETERS}) -> $t:\n    $$body",
    f"@classmethod\ndef $f[$$type_parameters]($s: type[$t], {_PARAMETERS}) -> $t:\n    $$body",
    f"def __new__[$$type_parameters]($s: type[$t], {_PARAMETERS}) -> $t:\n    $$body",
)
TYPE_VARIABLE = "$t = TypeVar($$args, **$$keywords)"
# The declarations of a TypeVar that `Self` can replace.
PLAIN_TYPE_VARIABLES = ("$t = TypeVar($name)", "$t = TypeVar($name, bound=$bound)")
# The arguments of a type that are values, not types.
VALUES = ("Literal[$$values]", "$m.Literal[$$values]", "Annotated[$type, $$values]", "$m.Annotated[$type, $$values]")
SELF_MODULES = ("typing", "typing_extensions")
METACLASSES = frozenset({"type", "ABCMeta", "EnumMeta", "EnumType"})
DEFERRED_ANNOTATIONS_MINIMUM = (3, 14)


class SelfType(PythonRefactoring[PythonCstNode]):
    """Replace a TypeVar that annotates `self` or `cls` of a method, and is its return type, by `Self`.

    `self` or `cls` loses its annotation, and every other use of the TypeVar in an annotation becomes `Self`. The
    TypeVar is a type parameter of the method, removed from its brackets, or is declared in this module. It must have
    no constraints, no default, no bound or the class or one of its bases as bound, and must not be used in the body or
    by another type parameter. A static method, a method of a metaclass or of a class that is generic over the TypeVar
    stays unchanged. A missing import of `Self` is added under `if TYPE_CHECKING:`. When `Self` is not bound before a
    converted method and min_python evaluates annotations, `from __future__ import annotations` is added too.

    Attributes:
        min_python: The oldest Python version that the project of the file supports.

    """

    min_python: tuple[int, int] = (3, 12)

    def __init__(self, file: Path) -> None:
        """Prepare the recipe for file."""
        super().__init__(file, PythonCstNode)

    def run(self) -> None:
        """Rewrite every eligible method, then commit the result.

        Each method with a TypeVar as the type of `self` or `cls` and as return type becomes an Outcome, named
        `Class.method`, with an UnsafeReason if it stays.
        """
        self.outcomes = []
        create = self.pattern_factory.create_statements
        runtime_imports = self._self_imports(self.body)
        guarded_imports = self._guarded_self_imports()
        module_reason = self._reason_to_keep_module([*runtime_imports, *guarded_imports])
        classes = match_pattern(self.body, create(CLASS), contained=True)
        metaclasses = _metaclasses(classes)
        converted: list[PythonCstNode] = []
        for owner in classes:
            for method in (m for text in METHODS for m in match_pattern(captured(owner, "$$body"), create(text), recursive=False)):
                definitions = _definitions(method)
                if not any(self._is_type_variable(node) for node in definitions):
                    continue
                class_reason = UnsafeReason.CLASS_IS_METACLASS if owner["$c"] in metaclasses else None
                reason = module_reason or class_reason or self._reason_to_keep(owner, method, definitions)
                self.record(f"{owner['$c']}.{method.nodes[0].name}", reason)
                if reason is None:
                    self._convert(method, definitions[0])
                    converted.extend(captured(method, "$s"))
        if converted:
            is_bound_first = any(node.offset < min(name.offset for name in converted) for node in runtime_imports)
            if not is_bound_first and self.min_python < DEFERRED_ANNOTATIONS_MINIMUM:
                add_future_annotations(self)
            if not runtime_imports and not guarded_imports:
                add_type_checking_import(self, "from typing import Self")
        self.commit()

    def _self_imports(self, statements: Sequence[PythonCstNode]) -> list[PythonCstNode]:
        """Return the statements that import typing's Self."""
        return [node for node in statements if any(imports_name(self, node, module, "Self") for module in SELF_MODULES)]

    def _guarded_self_imports(self) -> list[PythonCstNode]:
        """Return the statements in the `if TYPE_CHECKING:` blocks of the module that import typing's Self."""
        patterns = [self.pattern_factory.create_statements(block) for block in TYPE_CHECKING_BLOCKS]
        blocks = [match for pattern in patterns for match in match_pattern(self.body, pattern, recursive=False)]
        return [node for block in blocks for node in self._self_imports(captured(block, "$$includes"))]

    def _binds_another_self(self, self_imports: Sequence[PythonCstNode]) -> bool:
        """Return whether the file binds the name Self, in any scope, in another statement than self_imports."""
        source = "\n".join(statement.signature for statement in self.body)
        symbols = [symbol for table in _tables(symtable.symtable(source, "<module>", "exec")) for symbol in table.get_symbols()]
        if any(symbol.get_name() == "Self" and (symbol.is_assigned() or symbol.is_parameter()) for symbol in symbols):
            return True
        imports = match_pattern(self.body, self.pattern_factory.create_statements(IMPORT), contained=True)
        names = [name for match in imports for alias in captured(match, "$$names") for name in variables(alias) if name.name == "Self"]
        return any(not any(_is_within(name, known) for known in self_imports) for name in names)

    def _is_type_variable(self, definition: PythonCstNode) -> bool:
        """Return whether definition is a TypeVar: a type parameter, or the name of a declaration in this module."""
        return definition.parser_kind == "TypeVar" or bool(self._declarations(definition, (TYPE_VARIABLE,)))

    def _declarations(self, name: PythonCstNode, patterns: Sequence[str]) -> list[PatternMatch]:
        """Return the matches of patterns with the statement of the module that declares name."""
        statements = [statement for statement in self.body if _is_within(name, statement)]
        matches = [m for text in patterns for m in match_pattern(statements, self.pattern_factory.create_statements(text), recursive=False)]
        return [match for match in matches if captured(match, "$t")[0] is name]

    def _reason_to_keep_module(self, self_imports: Sequence[PythonCstNode]) -> UnsafeReason | None:
        """Return why no method in the file can use Self, or None if one can; self_imports import typing's Self."""
        if self.has_byte_order_mark:
            return UnsafeReason.FILE_HAS_BYTE_ORDER_MARK
        return UnsafeReason.SELF_ALREADY_BOUND if self._binds_another_self(self_imports) else None

    def _reason_to_keep(self, owner: PatternMatch, method: PatternMatch, definitions: Sequence[PythonCstNode]) -> UnsafeReason | None:
        """Return why the TypeVar of method, in the class owner, cannot become Self, or None if it can.

        The definitions are what the annotation of `self` or `cls` refers to.
        """
        if len(definitions) > 1:
            return UnsafeReason.TYPE_VARIABLE_BOUND_TWICE
        definition, name = definitions[0], _type_name(captured(method, "$t")[0])
        type_parameters = captured(method, "$$type_parameters")
        is_own = any(definition is node.children[0] for node in type_parameters)
        is_of_class = any(definition is node.children[0] for node in captured(owner, "$$type_parameters"))
        is_class_generic = is_of_class or _is_used(name, captured(owner, "$$bases", "$$keywords"))
        if is_class_generic or (definition.parser_kind == "TypeVar" and not is_own):
            return UnsafeReason.CLASS_IS_GENERIC if is_class_generic else UnsafeReason.BELONGS_TO_OUTER_SCOPE
        reason = self._reason_to_keep_bound(definition, {owner["$c"], *(base.signature for base in captured(owner, "$$bases"))})
        if reason is not None:
            return reason
        if _is_used(name, [node for node in type_parameters if node.children[0] is not definition]):
            return UnsafeReason.USED_BY_OTHER_TYPE_PARAMETER
        if _is_used(name, captured(method, "$$body")):
            return UnsafeReason.USED_IN_BODY
        return self._reason_to_keep_annotations(_annotations(method), name, definition)

    def _reason_to_keep_annotations(
        self, annotations: Sequence[PythonCstNode], name: str | None, definition: PythonCstNode
    ) -> UnsafeReason | None:
        """Return why the TypeVar definition, called name, cannot become Self in annotations, or None if it can."""
        patterns = [self.pattern_factory.create_expression(text) for text in VALUES]
        values = [match for pattern in patterns for match in match_pattern(annotations, [pattern], contained=True)]
        if _is_used(name, [value for match in values for value in captured(match, "$$values")]):
            return UnsafeReason.USED_AS_VALUE
        # TODO(FrancescoPezzella): libcst does not normalise names, so a use that spells the name in another way, such as with
        #  a full-width letter, is not found and stays.
        #  https://github.com/Instagram/LibCST/issues/1514
        uses = [use for annotation in annotations for use in _uses(annotation, name)]
        is_renameable = all(_type_name(use) == name and _refers_only_to(use, definition) for use in uses)
        return None if is_renameable else UnsafeReason.USE_NOT_RENAMEABLE

    def _reason_to_keep_bound(self, definition: PythonCstNode, classes: set[str]) -> UnsafeReason | None:
        """Return why the TypeVar definition is not plain or has another bound than one of classes, or None if it is fine."""
        if definition.parser_kind == "TypeVar":
            has_default = definition.parent is not None and any(node.parser_kind == "AssignEqual" for node in definition.parent.children)
            bounds = definition.children[-1:] if len(definition.children) > 1 else []
            is_plain = not has_default and not any(bound.parser_kind == "Tuple" for bound in bounds)
        else:
            declarations = self._declarations(definition, PLAIN_TYPE_VARIABLES)
            bounds = [bound for match in declarations for bound in captured(match, "$bound")]
            is_plain = bool(declarations)
        if not is_plain:
            return UnsafeReason.HAS_CONSTRAINTS_OR_DEFAULT
        return None if all(_type_name(bound) in classes for bound in bounds) else UnsafeReason.BOUND_NOT_THE_CLASS

    def _convert(self, method: PatternMatch, definition: PythonCstNode) -> None:
        """Remove the annotation of `self` or `cls` of method, and write `Self` for the TypeVar definition in the others.

        A type parameter of the method is removed, with the brackets if it is the only one.
        """
        name = _type_name(captured(method, "$t")[0])
        parameter = captured(method, "$s")[0].parent
        type_parameters = captured(method, "$$type_parameters")
        others = [node for node in type_parameters if node.children[0] is not definition]
        if len(others) < len(type_parameters):
            remaining = f"[{', '.join(node.signature for node in others)}]" if others else ""
            self.replace(remaining, [type_parameters[0].parent], include_whitespace=False, include_comments=False)
        self.replace(method["$s"], [parameter], include_whitespace=False, include_comments=False)
        for use in (use for annotation in _annotations(method) for use in _uses(annotation, name)):
            if not _is_within(use, parameter):
                self.replace("Self", [use], include_whitespace=False, include_comments=False)


def _definitions(method: PatternMatch) -> list[PythonCstNode]:
    """Return what the annotation of `self` or `cls` of method refers to, if it is only a name."""
    annotation = captured(method, "$t")[0]
    return [reference.node for reference in annotation.references] if _type_name(annotation) else []


def _annotations(method: PatternMatch) -> list[PythonCstNode]:
    """Return the annotations of the parameters of method and its return annotation."""
    body = captured(method, "$$body")[0]
    nodes = [node for node in traverse(method.nodes[0]) if isinstance(node, PythonCstNode)]
    return [node for node in nodes if node.parser_kind == "Annotation" and node.offset < body.offset]


def _uses(annotation: PythonCstNode, name: str | None) -> list[PythonCstNode]:
    """Return each variable called name in annotation, and each string whose expression uses name."""
    names = [variable for variable in variables(annotation) if variable.name == name]
    expressions = ((part, expression_in_string(part)) for part in traverse(annotation))
    return [*names, *(part for part, expression in expressions if expression and name in names_used(expression))]


def _refers_only_to(use: PythonCstNode, definition: PythonCstNode) -> bool:
    """Return whether use refers to definition, and to nothing else."""
    references = use.references
    return len(references) == 1 and references[0].node is definition


def _is_used(name: str | None, nodes: Sequence[PythonCstNode]) -> bool:
    """Return whether nodes use name, also in a string that holds an expression."""
    return any(name in names_used(node) for node in nodes)


def _type_name(node: PythonCstNode) -> str | None:
    """Return the name that node refers to as a type: that of a Name, or the text of a string as in `"T"`."""
    if node.parser_kind == "Name":
        return node.name
    text = node.signature[1:-1]
    return text if node.parser_kind == "SimpleString" and text.isidentifier() else None


def _is_within(node: PythonCstNode, outer: PythonCstNode) -> bool:
    """Return whether node is outer or inside it."""
    return outer.offset <= node.offset and node.end_offset <= outer.end_offset


def _metaclasses(classes: Sequence[PatternMatch]) -> set[str]:
    """Return the names in METACLASSES and those of the classes that inherit from one of them, also indirectly."""
    names: set[str] = set()
    found = set(METACLASSES)
    while found > names:
        names = found
        bases = [(owner["$c"], _base_name(base)) for owner in classes for base in captured(owner, "$$bases")]
        found = names | {name for name, base_name in bases if base_name in names}
    return names


def _base_name(base: PythonCstNode) -> str:
    """Return the last part of the name of base, a base class such as `abc.ABCMeta`, without the parentheses around it."""
    return base.signature.strip("() \n").rpartition(".")[2]


def _tables(table: symtable.SymbolTable) -> Iterator[symtable.SymbolTable]:
    """Yield table and the tables of the scopes inside it."""
    yield table
    for child in table.get_children():
        yield from _tables(child)
