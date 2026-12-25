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
CONSTRUCTOR_IMPORTS = ("from typing import $$names", "from typing_extensions import $$names")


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
        pattern = self.pattern_factory.create_statements("$name = $constructor($$args, **$$kws)")
        for statement in self.body:
            for match in match_pattern([statement], pattern, recursive=False):
                self._remove_if_unused(statement, match.expansions["$name"][0], match.expansions["$constructor"][0])
        self.commit()

    def _remove_if_unused(self, declaration: PythonCstNode, name: PythonCstNode, constructor: PythonCstNode) -> None:
        """Remove declaration, which assigns a call of constructor to name, if nothing uses it and that is safe."""
        # The target can also be an attribute, as in `config.T = TypeVar("T")`.
        if constructor.name not in KINDS or name.parser_kind != "Name" or name.referenced_by:
            return
        reason = self._reason_to_keep_call(declaration, constructor) or self._reason_to_keep_name(declaration, name.name)
        self.outcomes.append(Outcome(name.name, changed=reason is None, reason=reason, kind=constructor.name))
        if reason is None:
            self.remove([declaration, *_comment_after(declaration)], include_comments=False)

    def _reason_to_keep_call(self, declaration: PythonCstNode, constructor: PythonCstNode) -> UnsafeReason | None:
        """Return why the call of constructor in declaration cannot be removed, or None if it can."""
        # The rewriter would remove the wrong text, because the offsets of the nodes count the mark.
        if declaration.translation_unit.content.startswith("\ufeff"):
            return UnsafeReason.FILE_HAS_BYTE_ORDER_MARK
        definitions = constructor.references
        if not definitions or not all(self._imports_from_typing(definition.node, constructor.name) for definition in definitions):
            return UnsafeReason.CONSTRUCTOR_NOT_FROM_TYPING
        if _argument_runs_code(declaration):
            return UnsafeReason.ARGUMENT_RUNS_CODE
        return None

    def _imports_from_typing(self, definition: PythonCstNode, name: str) -> bool:
        """Return whether definition imports name from typing or typing_extensions, without `as`."""
        patterns = (self.pattern_factory.create_statements(text) for text in CONSTRUCTOR_IMPORTS)
        matches = (match for pattern in patterns for match in match_pattern([definition], pattern, recursive=False))
        return any(imported.signature == name for match in matches for imported in match.expansions["$$names"])

    def _reason_to_keep_name(self, declaration: PythonCstNode, name: str) -> UnsafeReason | None:
        """Return why name, which declaration declares, has to stay, or None if it can go."""
        in_string = [statement for statement in self.body if statement is not declaration and _has_in_string(statement, name)]
        if any(node.name == "__all__" for statement in in_string for node in traverse(statement)):
            return UnsafeReason.EXPORTED_WITH_ALL
        if in_string:
            return UnsafeReason.MAYBE_USED_IN_STRING
        if _shares_its_line(declaration):
            return UnsafeReason.OTHER_CODE_ON_SAME_LINE
        if self.project is None:
            return UnsafeReason.NO_PROJECT_GIVEN
        if self.project.uses_elsewhere(Path(self.filename), name):
            return UnsafeReason.MAYBE_USED_IN_OTHER_FILE
        return None


def _has_in_string(statement: PythonCstNode, name: str) -> bool:
    """Return whether a string in statement, other than a docstring, has name as a word."""
    # A docstring is the only child of an expression statement.
    parts = (child for node in traverse(statement) if node.parser_kind != "Expr" for child in node.children)
    return any(part.parser_kind == "SimpleString" and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", part.signature) for part in parts)


def _argument_runs_code(declaration: PythonCstNode) -> bool:
    """Return whether an argument in declaration, which is a call itself, calls something, unpacks something or binds a name."""
    nodes = list(traverse(declaration))
    calls = [node for node in nodes if node.parser_kind == "Call"]
    unpacks = any(node.parser_kind == "Arg" and node.signature.startswith("*") for node in nodes)
    return len(calls) > 1 or unpacks or any(node.parser_kind == "NamedExpr" for node in nodes)


def _comment_after(declaration: PythonCstNode) -> list[PythonCstNode]:
    """Return the comment on the line where declaration ends, in a list that is empty if there is none."""
    line_ends = (child for child in declaration.children if child.parser_kind == "TrailingWhitespace")
    return [node for line_end in line_ends for node in line_end.children if node.parser_kind == "Comment"]


def _shares_its_line(declaration: PythonCstNode) -> bool:
    """Return whether a semicolon separates declaration from the statement before or after it."""
    statements = [statement for statement in (declaration.preceding_sibling, declaration) if statement is not None]
    return any(child.parser_kind == "Semicolon" for statement in statements for child in statement.children)
