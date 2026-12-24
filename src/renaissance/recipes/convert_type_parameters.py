# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that gives the functions that use a module-level TypeVar, ParamSpec or TypeVarTuple their own type parameter."""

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
        for statement in self.body:
            for constructor, prefix in PREFIXES.items():
                for match in self._matches(statement, f"$t = {constructor}($name, $$constraints, **$$keywords)"):
                    self._convert_functions(statement, match, prefix)
        self.commit()

    def _matches(self, statement: PythonCstNode, pattern: str) -> Sequence[PatternMatch]:
        """Return the match of pattern with statement itself, if there is one."""
        return match_pattern([statement], self.pattern_factory.create_statements(pattern), recursive=False)

    def _keyword(self, declaration: PythonCstNode, keyword: str) -> str | None:
        """Return the code of the argument of declaration called keyword, or None if it has none."""
        matches = self._matches(declaration, f"$t = $constructor($$arguments, **$$before, {keyword}=$value, **$$after)")
        return next((value.signature for match in matches for value in captured(match, "$value")), None)

    def _type_parameter(self, declaration: PythonCstNode, match: PatternMatch, prefix: str) -> str:
        """Return the code of the type parameter for declaration, such as `T: int = int`; it starts with prefix."""
        constraints = [node.signature for node in captured(match, "$$constraints")]
        bound = f"({', '.join(constraints)})" if constraints else self._keyword(declaration, "bound")
        default = self._keyword(declaration, "default")
        return f"{prefix}{match['$t']}{f': {bound}' if bound else ''}{f' = {default}' if default else ''}"

    def _reason_to_keep(self, declaration: PythonCstNode) -> UnsafeReason | None:
        """Return why no function can have the type variable of declaration as type parameter, or None if one can."""
        has_default = self._keyword(declaration, "default") is not None
        return UnsafeReason.DEFAULT_NEEDS_NEWER_PYTHON if has_default and self.min_python < DEFAULT_MINIMUM else None

    def _convert_functions(self, declaration: PythonCstNode, match: PatternMatch, prefix: str) -> None:
        """Add the type parameter for declaration to the outermost functions that use it in their signature."""
        name = captured(match, "$t")[0]
        type_parameter = self._type_parameter(declaration, match, prefix)
        declaration_reason = self._reason_to_keep(declaration)
        uses = [reference.node for reference in name.referenced_by]
        classes = [owner for use in uses for owner in _generic_classes(use)]
        users = [function for use in uses for function in _signature_functions(use)]
        converted: list[PythonCstNode] = []
        for function in users:
            if _is_in(function, converted) or _has_ancestor_in(function, users):
                continue
            converted.append(function)
            reason = UnsafeReason.CLASS_IS_GENERIC if _has_ancestor_in(function, classes) else declaration_reason
            self.record(function.name, reason)
            if reason is None:
                identifier = next(child for child in function.children if child.parser_kind == "Name")
                self.replace(f"{function.name}[{type_parameter}]", [identifier], include_whitespace=False, include_comments=False)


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


def _is_in(node: PythonCstNode, nodes: Sequence[PythonCstNode]) -> bool:
    """Return whether node itself is one of nodes."""
    return any(node is other for other in nodes)


def _has_ancestor_in(node: PythonCstNode, nodes: Sequence[PythonCstNode]) -> bool:
    """Return whether one of nodes is around node."""
    return any(_is_in(ancestor, nodes) for ancestor in _ancestors(node))
