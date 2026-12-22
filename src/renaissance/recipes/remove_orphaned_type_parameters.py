# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that removes module-level TypeVar, ParamSpec and TypeVarTuple declarations that nothing uses."""

import re
from pathlib import Path

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree.match_finder import match_pattern
from renaissance.utils.ast_utils import traverse
lazy from renaissance.project.python_project import PythonProject

KINDS = ("TypeVar", "ParamSpec", "TypeVarTuple")


class RemoveOrphanedTypeParameters(PythonRefactoring[PythonCstNode]):
    """Remove each module-level TypeVar, ParamSpec and TypeVarTuple declaration that nothing uses.

    A comment after the declaration goes with it. One above it stays, because it can be about the next statement too.

    Attributes:
        project: The project of the file, to see what its other files use; without it, every declaration stays.

    """

    project: PythonProject | None = None

    def __init__(self, file: Path) -> None:
        """Prepare the recipe for file."""
        super().__init__(file, PythonCstNode)

    def run(self) -> None:
        """Remove every unused declaration where that is safe, then commit the result.

        Each unused declaration becomes an Outcome with its kind, and with an UnsafeReason if it stays.
        """
        self.outcomes = []
        patterns = {kind: self.pattern_factory.create_statements(f"$name = {kind}($$args, **$$kws)") for kind in KINDS}
        for statement in self.body:
            for kind, pattern in patterns.items():
                for match in match_pattern([statement], pattern, recursive=False):
                    self._remove_if_unused(statement, match.expansions["$name"][0], kind)
        self.commit()

    def _remove_if_unused(self, declaration: PythonCstNode, name: PythonCstNode, kind: str) -> None:
        """Remove declaration, which assigns a kind of type parameter to name, if nothing uses it and that is safe."""
        # The target can also be an attribute, as in `config.T = TypeVar("T")`.
        if name.parser_kind != "Name" or name.referenced_by:
            return
        reason = self._reason_to_keep(declaration, name.name)
        self.outcomes.append(Outcome(name.name, changed=reason is None, reason=reason, kind=kind))
        if reason is None:
            self.remove([declaration, *_comment_after(declaration)], include_comments=False)

    def _reason_to_keep(self, declaration: PythonCstNode, name: str) -> UnsafeReason | None:
        """Return why the unused declaration of name cannot be removed, or None if it can."""
        if self._is_named_in_a_string(declaration, name):
            return UnsafeReason.NAMED_IN_STRING
        if _shares_its_line(declaration):
            return UnsafeReason.SHARES_ITS_LINE
        if self.project is None:
            return UnsafeReason.PROJECT_UNKNOWN
        if self.project.uses_elsewhere(Path(self.filename), name):
            return UnsafeReason.IMPORTED_ELSEWHERE_IN_PROJECT
        return None

    def _is_named_in_a_string(self, declaration: PythonCstNode, name: str) -> bool:
        """Return whether a string outside declaration, other than a docstring, has name as a word."""
        nodes = (node for statement in self.body if statement is not declaration for node in traverse(statement))
        # A docstring is the only child of an expression statement.
        parts = (child for node in nodes if node.parser_kind != "Expr" for child in node.children)
        return any(part.parser_kind == "SimpleString" and re.search(rf"\b{re.escape(name)}\b", part.signature) for part in parts)


def _comment_after(declaration: PythonCstNode) -> list[PythonCstNode]:
    """Return the comment on the line where declaration ends, in a list that is empty if there is none."""
    line_ends = (child for child in declaration.children if child.parser_kind == "TrailingWhitespace")
    return [node for line_end in line_ends for node in line_end.children if node.parser_kind == "Comment"]


def _shares_its_line(declaration: PythonCstNode) -> bool:
    """Return whether a semicolon separates declaration from the statement before or after it."""
    statements = [statement for statement in (declaration.preceding_sibling, declaration) if statement is not None]
    return any(child.parser_kind == "Semicolon" for statement in statements for child in statement.children)
