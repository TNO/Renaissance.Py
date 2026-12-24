# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that gives the functions that use a module-level TypeVar, ParamSpec or TypeVarTuple their own type parameter."""

import itertools
import symtable
from typing import NamedTuple
lazy from collections.abc import Iterator, Sequence
lazy from pathlib import Path

from renaissance.integrations.python.ast.cst_names import names_bound, names_used, variables
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.python_refactoring import PythonRefactoring, captured
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.recipes.type_variable_declarations import imports_from_typing, reason_to_keep_declaration
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
from renaissance.syntax_tree.semantic_kind import SemanticKind
from renaissance.utils.ast_utils import traverse

DECLARATION = "$t = $constructor($name, $$constraints, **$$keywords)"
CALL = "$t = $constructor($$arguments, **$$keywords)"
# What a type parameter starts with, for each constructor of a type variable.
PREFIXES = {"TypeVar": "", "ParamSpec": "**", "TypeVarTuple": "*"}
# Variance has no meaning for a function, so its keywords can go.
VARIANCE = frozenset({"covariant", "contravariant", "infer_variance"})
KEYWORDS = {
    "TypeVar": VARIANCE | {"bound", "default"},
    "ParamSpec": VARIANCE | {"default"},
    "TypeVarTuple": frozenset({"default"}),
}
DEFAULT_MINIMUM = (3, 13)


class _TypeParameter(NamedTuple):
    """A type parameter for a function.

    Attributes:
        name: Its name.
        text: Its code, such as `T: int = int`.
        has_default: Whether it has a default.
        argument_names: The names in its bound, constraints and default.
        reason: Why the function cannot get it, or None if it can.

    """

    name: str
    text: str
    has_default: bool
    argument_names: frozenset[str]
    reason: UnsafeReason | None


class ConvertTypeParameters(PythonRefactoring[PythonCstNode]):
    """Give each function with a module-level type variable in its signature a type parameter, as in `def first[T](x: T) -> T`.

    A type variable is a TypeVar, a ParamSpec or a TypeVarTuple. Its bound, constraints and default go into the type
    parameter, and its declaration stays. A function inside a converted one uses the type parameter of that function, and
    a method of a class that is generic over the type variable uses the one of the class. A function stays unchanged when
    one of its type variables cannot be converted safely.

    Attributes:
        min_python: The oldest Python version that the project of the file supports.

    """

    min_python: tuple[int, int] = (3, 12)

    def __init__(self, file: Path) -> None:
        """Prepare the recipe for file."""
        super().__init__(file, PythonCstNode)

    def run(self) -> None:
        """Convert every eligible function, then commit the result.

        Each function with a type variable in its signature becomes an Outcome, with an UnsafeReason if it stays.
        """
        self.outcomes = []
        declarations = [match for match in self._matches(self.body, DECLARATION) if match["$constructor"] in PREFIXES]
        # The type parameters of each function, by the position of the function.
        found: dict[int, tuple[PythonCstNode, list[_TypeParameter]]] = {}
        for declaration in declarations:
            for function, type_parameter in self._type_parameters(declaration):
                found.setdefault(function.offset, (function, []))[1].append(type_parameter)
        other_names = self._other_type_variables(declarations)
        all_names = other_names | {declaration["$t"] for declaration in declarations}
        for _, (function, type_parameters) in sorted(found.items()):
            added = [new for new in type_parameters if new.reason is not UnsafeReason.CLASS_IS_GENERIC]
            reason = _reason_to_keep(function, added, other_names, all_names) if added else UnsafeReason.CLASS_IS_GENERIC
            self.record(function.name, reason)
            if reason is None:
                self._convert(function, added)
        self.commit()

    def _matches(self, statements: Sequence[PythonCstNode], pattern: str) -> Sequence[PatternMatch]:
        """Return the matches of pattern with statements themselves."""
        return match_pattern(statements, self.pattern_factory.create_statements(pattern), recursive=False)

    def _other_type_variables(self, declarations: Sequence[PatternMatch]) -> set[str]:
        """Return the names of the type variables in the file that are not one of declarations, and `AnyStr`."""
        matches = match_pattern(self.body, self.pattern_factory.create_statements(CALL), contained=True)
        known = [declaration.nodes[0] for declaration in declarations]
        others = [match for match in matches if not any(match.nodes[0] is node for node in known)]
        return {"AnyStr"} | {match["$t"] for match in others if match["$constructor"].rpartition(".")[2] in PREFIXES}

    def _type_parameters(self, declaration: PatternMatch) -> Iterator[tuple[PythonCstNode, _TypeParameter]]:
        """Yield the outermost functions with the type variable of declaration in their signature, with the type parameter for it."""
        name = captured(declaration, "$t")[0]
        arguments = {keyword: self._keyword(declaration, keyword) for keyword in ("bound", "default")}
        values = [*captured(declaration, "$$constraints"), *(value for value in arguments.values() if value)]
        type_parameter = _TypeParameter(
            name.name,
            _text(declaration, arguments["bound"], arguments["default"]),
            arguments["default"] is not None,
            frozenset[str]().union(*(names_used(value) for value in values)),
            self._reason_to_keep_declaration(declaration, arguments) or self._reason_to_keep_values(declaration, values),
        )
        uses = [reference.node for reference in name.referenced_by]
        classes = [owner for use in uses for owner in _generic_classes(use)]
        users = {function.offset: function for use in uses for function in _signature_functions(use)}
        functions = list(users.values())
        for function in functions:
            if _has_ancestor_in(function, functions):
                continue
            reason = type_parameter.reason
            if _has_ancestor_in(function, classes):
                reason = UnsafeReason.CLASS_IS_GENERIC
            elif reason is None and any(_is_evaluated_outside(use, function) for use in uses):
                reason = UnsafeReason.READ_BY_DECORATOR_OR_DEFAULT
            elif reason is None and any(self._is_read_inside(use, function) for use in uses):
                reason = UnsafeReason.USED_IN_BODY
            yield function, type_parameter._replace(reason=reason)

    def _keyword(self, declaration: PatternMatch, keyword: str) -> PythonCstNode | None:
        """Return the argument of declaration called keyword, or None if it has none."""
        pattern = f"$t = $constructor($$arguments, **$$before, {keyword}=$value, **$$after)"
        return next((value for match in self._matches([_statement(declaration)], pattern) for value in captured(match, "$value")), None)

    def _reason_to_keep_declaration(self, declaration: PatternMatch, arguments: dict[str, PythonCstNode | None]) -> UnsafeReason | None:
        """Return why no function can get the type variable of declaration, with its bound and default in arguments, or None if one can."""
        name, constructor = captured(declaration, "$t", "$constructor")
        reason = reason_to_keep_declaration(self, _statement(declaration), constructor)
        if reason is not None:
            return reason
        definitions = [
            [found for found in reference.node.references if found.properties["name"] == name.name] for reference in name.referenced_by
        ]
        if any(len(nodes) > 1 for nodes in definitions):
            return UnsafeReason.TYPE_VARIABLE_BOUND_TWICE
        keywords = {node.signature.partition("=")[0].strip() for node in captured(declaration, "$$keywords")}
        bound = arguments["bound"]
        has_other_constraints = constructor.name != "TypeVar" and bool(captured(declaration, "$$constraints"))
        if keywords - KEYWORDS[constructor.name] or has_other_constraints or (bound is not None and bound.signature == "None"):
            return UnsafeReason.ARGUMENT_NOT_SUPPORTED
        needs_newer_python = arguments["default"] is not None and self.min_python < DEFAULT_MINIMUM
        return UnsafeReason.DEFAULT_NEEDS_NEWER_PYTHON if needs_newer_python else None

    def _reason_to_keep_values(self, declaration: PatternMatch, values: Sequence[PythonCstNode]) -> UnsafeReason | None:
        """Return why values, the bound, constraints and default of declaration, can mean something else later in the file, or None."""
        names = {name.name for value in values for name in variables(value)}
        later = [statement for statement in self.body if statement.offset > _statement(declaration).offset]
        return UnsafeReason.NAME_HAS_OTHER_MEANING if names and names & names_bound(later) else None

    def _is_read_inside(self, use: PythonCstNode, function: PythonCstNode) -> bool:
        """Return whether the code in function reads the object of use: not in an annotation, a string or the type of a `typing.cast`."""
        around = list(_ancestors(use))
        if use.parser_kind != "Name" or not any(node is function for node in around):
            return False
        inside = list(itertools.takewhile(lambda node: node is not function, around))
        if any(node.parser_kind in {"Annotation", "TypeParameters"} for node in inside):
            return False
        calls = [node for node in inside if node.parser_kind == "Call"]
        pattern = [self.pattern_factory.create_expression("$function($type, $value)")]
        matches = [match for call in calls for match in match_pattern([call], pattern, recursive=False)]
        types = [node for match in matches if self._is_typing_cast(captured(match, "$function")[0]) for node in captured(match, "$type")]
        return not any(node is use or _has_ancestor_in(use, [node]) for node in types)

    def _is_typing_cast(self, function: PythonCstNode) -> bool:
        """Return whether function is `cast` from typing, as in `cast` or `typing.cast`, which ignores the type it gets."""
        module, _, name = function.signature.rpartition(".")
        if name != "cast":
            return False
        definitions = [reference.node for reference in variables(function)[0].references]
        if module:
            return bool(definitions) and all(_imports_typing_as(node, module) for node in definitions)
        return bool(definitions) and all(imports_from_typing(self, node, name) for node in definitions)

    def _convert(self, function: PythonCstNode, added: Sequence[_TypeParameter]) -> None:
        """Add the type parameters in added to function, after the ones it has, but with those that have a default last."""
        brackets = [child for child in function.children if child.parser_kind == "TypeParameters"]
        parameters = [(_has_default(node), node.signature) for node in _type_parameter_nodes(function)]
        parameters += [(new.has_default, new.text) for new in added]
        # Python requires those with a default to be last; sorting on that alone keeps the order of the others.
        text = f"[{', '.join(text for _, text in sorted(parameters, key=lambda parameter: parameter[0]))}]"
        identifier = next(child for child in function.children if child.parser_kind == "Name")
        target, replacement = (brackets[0], text) if brackets else (identifier, f"{function.name}{text}")
        self.replace(replacement, [target], include_whitespace=False, include_comments=False)


def _statement(declaration: PatternMatch) -> PythonCstNode:
    """Return the statement of declaration, a match of DECLARATION."""
    statement = captured(declaration, "$t")[0]
    while not statement.is_statement and statement.parent is not None:
        statement = statement.parent
    return statement


def _text(declaration: PatternMatch, bound: PythonCstNode | None, default: PythonCstNode | None) -> str:
    """Return the code of the type parameter for declaration with bound and default, such as `T: int = int`."""
    constraints = [node.signature for node in captured(declaration, "$$constraints")]
    text = f"{PREFIXES[declaration['$constructor']]}{declaration['$t']}"
    if constraints:
        text += f": ({', '.join(constraints)})"
    elif bound is not None:
        text += f": {bound.signature}"
    return text if default is None else f"{text} = {default.signature}"


def _reason_to_keep(
    function: PythonCstNode, added: Sequence[_TypeParameter], other_names: set[str], all_names: set[str]
) -> UnsafeReason | None:
    """Return why function cannot get the type parameters in added, or None if it can.

    The names of all type variables in the file are in all_names, and those that cannot be converted in other_names.
    """
    reason = next((new.reason for new in added if new.reason), None)
    if reason is not None:
        return reason
    argument_names = {name for new in added for name in new.argument_names}
    needed = (_names_in_signature(function) & other_names) | (argument_names & all_names)
    if needed - {new.name for new in added}:
        return UnsafeReason.USES_OTHER_TYPE_VARIABLE
    return UnsafeReason.NAME_HAS_OTHER_MEANING if argument_names & _names_bound_around(function) else None


def _names_in_signature(function: PythonCstNode) -> set[str]:
    """Return the names in the annotations of function, also those of attributes and in strings."""
    parts = [child for child in function.children if child.parser_kind in {"Parameters", "Annotation"}]
    annotations = [node for part in parts for node in traverse(part) if node.parser_kind == "Annotation"]
    names = {node.name for annotation in annotations for node in traverse(annotation) if node.parser_kind == "Name"}
    return names.union(*(names_used(annotation) for annotation in annotations))


def _names_bound_around(function: PythonCstNode) -> set[str]:
    """Return the names of the type parameters of function, and those that the classes and functions around it bind.

    For a function that is not at module level, also the names that it binds itself, or another function near it.
    """
    names = {node.children[0].name for node in _type_parameter_nodes(function)}
    *_, statement, _ = [function, *_ancestors(function)]
    if statement is function:
        return names
    scopes = _scopes(symtable.symtable(statement.signature, "<module>", "exec"))
    return names | {symbol.get_name() for scope in scopes for symbol in scope.get_symbols() if symbol.is_local()}


def _scopes(table: symtable.SymbolTable) -> Iterator[symtable.SymbolTable]:
    """Yield the tables of the scopes inside table."""
    for child in table.get_children():
        yield child
        yield from _scopes(child)


def _type_parameter_nodes(function: PythonCstNode) -> list[PythonCstNode]:
    """Return the type parameters that function has."""
    brackets = [child for child in function.children if child.parser_kind == "TypeParameters"]
    return [node for bracket in brackets for node in bracket.children if node.parser_kind == "TypeParam"]


def _is_evaluated_outside(use: PythonCstNode, function: PythonCstNode) -> bool:
    """Return whether use is in a decorator or parameter default of function, which do not see its type parameters."""
    around = list(_ancestors(use))
    if not any(node is function for node in around):
        return False
    kinds = [node.parser_kind for node in itertools.takewhile(lambda node: node is not function, around)]
    return kinds[-1:] == ["Decorator"] or (kinds[-1:] == ["Parameters"] and "Annotation" not in kinds)


def _has_default(type_parameter: PythonCstNode) -> bool:
    """Return whether type_parameter, a node of an existing bracket, has a default."""
    return any(child.parser_kind == "AssignEqual" for child in type_parameter.children)


def _ancestors(node: PythonCstNode) -> Iterator[PythonCstNode]:
    """Yield the nodes around node, the closest first."""
    parent = node.parent
    while parent is not None:
        yield parent
        parent = parent.parent


def _signature_functions(use: PythonCstNode) -> list[PythonCstNode]:
    """Return the function that has use in the annotation of a parameter or in its return type, if there is one."""
    around = list(_ancestors(use))
    functions = [node for node in around if node.semantic_kind == SemanticKind.FUNCTION]
    owners = [node.parent for node in around if node.parser_kind == "Annotation" and node.parent is not None]
    is_in_signature = any(owner.parser_kind == "Param" or owner.semantic_kind == SemanticKind.FUNCTION for owner in owners)
    return functions[:1] if is_in_signature else []


def _generic_classes(use: PythonCstNode) -> list[PythonCstNode]:
    """Return the class that has use in one of its bases, as in `class Box(Generic[T])`, if there is one."""
    arguments = [node for node in _ancestors(use) if node.parser_kind == "Arg" and not _is_keyword(node)]
    return [node.parent for node in arguments if node.parent is not None and node.parent.parser_kind == "ClassDef"][:1]


def _imports_typing_as(definition: PythonCstNode, name: str) -> bool:
    """Return whether definition imports the module typing under name, as in `import typing` or `import typing as t`."""
    text = "typing" if name == "typing" else f"typing as {name}"
    return definition.parser_kind == "Import" and any(alias.signature == text for alias in definition.children)


def _is_keyword(argument: PythonCstNode) -> bool:
    """Return whether argument has a keyword, as in `class Box(metaclass=Meta)`."""
    return any(child.parser_kind == "AssignEqual" for child in argument.children)


def _has_ancestor_in(node: PythonCstNode, nodes: Sequence[PythonCstNode]) -> bool:
    """Return whether one of nodes is around node."""
    return any(ancestor is other for ancestor in _ancestors(node) for other in nodes)
