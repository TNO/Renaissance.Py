# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that gives the functions that use a module-level TypeVar their own type parameter."""

lazy from collections.abc import Iterator, Sequence
lazy from pathlib import Path

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.python_refactoring import PythonRefactoring, captured
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree.match_finder import match_pattern
from renaissance.syntax_tree.semantic_kind import SemanticKind

TYPE_VARIABLE = "$t = TypeVar($name)"


class ConvertTypeParameters(PythonRefactoring[PythonCstNode]):
    """Give each function with a module-level TypeVar in its signature a type parameter, as in `def first[T](x: T) -> T`.

    The declaration of the TypeVar stays. A function inside a converted one uses the type parameter of that function. A
    method of a class that is generic over the TypeVar stays unchanged.
    """

    def __init__(self, file: Path) -> None:
        """Prepare the recipe for file."""
        super().__init__(file, PythonCstNode)

    def run(self) -> None:
        """Convert every eligible function, then commit the result.

        Each function with a TypeVar in its signature becomes an Outcome, with an UnsafeReason if it stays.
        """
        self.outcomes = []
        for match in match_pattern(self.body, self.pattern_factory.create_statements(TYPE_VARIABLE), recursive=False):
            for name in captured(match, "$t"):
                self._convert_functions(name)
        self.commit()

    def _convert_functions(self, name: PythonCstNode) -> None:
        """Add a type parameter to the outermost functions that use the TypeVar called name in their signature."""
        uses = [reference.node for reference in name.referenced_by]
        classes = [owner for use in uses for owner in _generic_classes(use)]
        users = [function for use in uses for function in _signature_functions(use)]
        converted: list[PythonCstNode] = []
        for function in users:
            if _is_in(function, converted) or _has_ancestor_in(function, users):
                continue
            converted.append(function)
            reason = UnsafeReason.CLASS_IS_GENERIC if _has_ancestor_in(function, classes) else None
            self.record(function.name, reason)
            if reason is None:
                identifier = next(child for child in function.children if child.parser_kind == "Name")
                self.replace(f"{function.name}[{name.name}]", [identifier], include_whitespace=False, include_comments=False)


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
