# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that removes module-level TypeVar, ParamSpec and TypeVarTuple declarations that nothing uses."""

lazy from pathlib import Path

lazy import libcst as cst

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_parameter_declarations import find_type_param_declarations, type_param_constructor_name
from renaissance.recipes.type_parameter_rules import UnsafeReason, is_safe_to_remove, mark_unsafe, outcomes_of
from renaissance.recipes.type_parameter_uses import uses_of
from renaissance.utils.cst_utils import trailing_of_sole_statement


class RemoveOrphanedTypeParameters(PythonRefactoring[PythonCstNode]):
    """Remove every module-level TypeVar, ParamSpec and TypeVarTuple declaration that nothing uses.

    A declaration that is_safe_to_remove rejects is kept.

    Attributes:
        project_wide_imported_names: Names other project files import from this file; never removed.

    """

    project_wide_imported_names: frozenset[str] = frozenset()

    def __init__(self, file: Path, tree: PythonCstNode | None = None) -> None:
        """Prepare the recipe for file, parsed with the CST backend unless tree is that parse already."""
        super().__init__(file, PythonCstNode, tree)

    def run(self) -> None:
        """Remove every unused declaration that may be removed, then commit the result if anything changed.

        Each unused declaration becomes an Outcome with its kind: changed if removed, else with its UnsafeReason.
        """
        root = self.typed_root
        module = root.translation_unit.atu

        results: dict[str, str] = {}
        reasons: dict[str, UnsafeReason] = {}
        kinds: dict[str, str] = {}
        for name, decl_stmt in find_type_param_declarations(module).items():
            kinds[name] = type_param_constructor_name(decl_stmt)
            if uses_of(root, name, decl_stmt):
                continue

            reason = is_safe_to_remove(module, name, self.project_wide_imported_names)
            if reason is not None:
                mark_unsafe(results, reasons, name, reason)
                continue

            self._remove_declaration(decl_stmt)
            results[name] = "fixed"

        self.outcomes = outcomes_of(results, reasons, kinds)
        if any(outcome.changed for outcome in self.outcomes):
            self.commit()

    def _remove_declaration(self, decl_stmt: cst.Assign) -> None:
        """Remove decl_stmt's statement from the file, with the comment trailing it when it is alone on its line."""
        unit = self.typed_root.translation_unit
        targets: list[cst.CSTNode] = [decl_stmt]
        trailing = trailing_of_sole_statement(unit.atu, decl_stmt)
        if trailing is not None and trailing.comment is not None:
            targets.append(trailing.comment)
        # TODO(FrancescoPezzella): enable once comment blocks get correctly deleted
        #  https://github.com/TNO/Renaissance.Py/issues/189
        self.remove([unit.wrappers[target] for target in targets], include_comments=False)
