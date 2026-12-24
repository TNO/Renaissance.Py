# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that gives the functions that use a module-level TypeVar, ParamSpec or TypeVarTuple their own type parameter."""

from typing import NamedTuple
lazy from collections.abc import Iterator, Sequence
lazy from pathlib import Path

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.python_refactoring import PythonRefactoring, captured
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
from renaissance.syntax_tree.semantic_kind import SemanticKind

# What a type parameter starts with, for each constructor of a type variable.
PREFIXES = {"TypeVar": "", "ParamSpec": "**", "TypeVarTuple": "*"}
DEFAULT_MINIMUM = (3, 13)


class _TypeParameter(NamedTuple):
    """A type parameter for a function.

    Attributes:
        text: Its code, such as `T: int = int`.
        has_default: Whether it has a default.
        reason: Why the function cannot get it, or None if it can.

    """

    text: str
    has_default: bool
    reason: UnsafeReason | None = None


class ConvertTypeParameters(PythonRefactoring[PythonCstNode]):
    """Give each function with a module-level type variable in its signature a type parameter, as in `def first[T](x: T) -> T`.

    A type variable is a TypeVar, a ParamSpec or a TypeVarTuple. Its bound, constraints and default go into the type
    parameter, and its declaration stays. A function inside a converted one uses the type parameter of that function. A
    method of a class that is generic over the type variable stays unchanged.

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
        # The type parameters of each function, by the position of the function.
        found: dict[int, tuple[PythonCstNode, list[_TypeParameter]]] = {}
        for statement in self.body:
            for constructor, prefix in PREFIXES.items():
                for match in self._matches(statement, f"$t = {constructor}($name, $$constraints, **$$keywords)"):
                    for function, type_parameter in self._type_parameters(statement, match, prefix):
                        found.setdefault(function.offset, (function, []))[1].append(type_parameter)
        for _, (function, type_parameters) in sorted(found.items()):
            self._convert(function, type_parameters)
        self.commit()

    def _matches(self, statement: PythonCstNode, pattern: str) -> Sequence[PatternMatch]:
        """Return the match of pattern with statement itself, if there is one."""
        return match_pattern([statement], self.pattern_factory.create_statements(pattern), recursive=False)

    def _keyword(self, declaration: PythonCstNode, keyword: str) -> str | None:
        """Return the code of the argument of declaration called keyword, or None if it has none."""
        matches = self._matches(declaration, f"$t = $constructor($$arguments, **$$before, {keyword}=$value, **$$after)")
        return next((value.signature for match in matches for value in captured(match, "$value")), None)

    def _type_parameters(
        self, declaration: PythonCstNode, match: PatternMatch, prefix: str
    ) -> Iterator[tuple[PythonCstNode, _TypeParameter]]:
        """Yield the outermost functions with the type variable of declaration in their signature, with the type parameter for it."""
        default = self._keyword(declaration, "default")
        text = f"{prefix}{self._name_and_bound(declaration, match)}{f' = {default}' if default else ''}"
        needs_newer_python = default is not None and self.min_python < DEFAULT_MINIMUM
        declaration_reason = UnsafeReason.DEFAULT_NEEDS_NEWER_PYTHON if needs_newer_python else None
        uses = [reference.node for name in captured(match, "$t") for reference in name.referenced_by]
        classes = [owner for use in uses for owner in _generic_classes(use)]
        users = {function.offset: function for use in uses for function in _signature_functions(use)}
        for function in users.values():
            if not _has_ancestor_in(function, list(users.values())):
                reason = UnsafeReason.CLASS_IS_GENERIC if _has_ancestor_in(function, classes) else declaration_reason
                yield function, _TypeParameter(text, default is not None, reason)

    def _name_and_bound(self, declaration: PythonCstNode, match: PatternMatch) -> str:
        """Return the name that declaration declares with its bound or constraints, such as `T: int` or `T: (int, str)`."""
        constraints = [node.signature for node in captured(match, "$$constraints")]
        bound = f"({', '.join(constraints)})" if constraints else self._keyword(declaration, "bound")
        return f"{match['$t']}: {bound}" if bound else match["$t"]

    def _convert(self, function: PythonCstNode, type_parameters: Sequence[_TypeParameter]) -> None:
        """Add type_parameters to function, except those of the class around it, and record its Outcome.

        If one of them has to stay, all stay, because a function cannot mix old and new type variables.
        """
        added = [new for new in type_parameters if new.reason is not UnsafeReason.CLASS_IS_GENERIC]
        reason = next((new.reason for new in added if new.reason), None) if added else UnsafeReason.CLASS_IS_GENERIC
        self.record(function.name, reason)
        if reason is not None:
            return
        brackets = [child for child in function.children if child.parser_kind == "TypeParameters"]
        existing = [node for bracket in brackets for node in bracket.children if node.parser_kind == "TypeParam"]
        all_parameters = [*(_TypeParameter(node.signature, _has_default(node)) for node in existing), *added]
        # Sorting keeps the order of the others; Python requires those with a default to be last.
        text = f"[{', '.join(parameter.text for parameter in sorted(all_parameters, key=lambda parameter: parameter.has_default))}]"
        identifier = next(child for child in function.children if child.parser_kind == "Name")
        target, replacement = (brackets[0], text) if brackets else (identifier, f"{function.name}{text}")
        self.replace(replacement, [target], include_whitespace=False, include_comments=False)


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
    arguments = [node for node in _ancestors(use) if node.parser_kind == "Arg"]
    return [node.parent for node in arguments if node.parent is not None and node.parent.parser_kind == "ClassDef"][:1]


def _has_ancestor_in(node: PythonCstNode, nodes: Sequence[PythonCstNode]) -> bool:
    """Return whether one of nodes is around node."""
    return any(ancestor is other for ancestor in _ancestors(node) for other in nodes)
