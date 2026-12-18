# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that adds PEP 695 type parameters to the functions that use a module-level TypeVar, ParamSpec or TypeVarTuple."""

from typing import cast
lazy from collections.abc import Iterator, Mapping, Sequence
lazy from pathlib import Path

import libcst as cst

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_parameter_declarations import (
    declared_default,
    find_type_param_declarations,
    type_param_constructor_name,
    type_param_text,
    type_params_bracket,
)
from renaissance.recipes.type_parameter_rules import (
    UnsafeReason,
    conversion_refusal,
    imported_conversion_refusal,
    mark_unsafe,
    outcomes_of,
)
from renaissance.recipes.type_parameter_uses import generic_classes, owning_function, signature_function, uses_of
from renaissance.utils.cst_utils import module_statements

MIN_SUPPORTED_PYTHON = (3, 12)

# The status, reason and kind of each name, as the steps of run() record them.
type _Statuses = tuple[dict[str, str], dict[str, UnsafeReason], dict[str, str]]
# A name with its declaration, the statement binding it in this module, and the module declaring it.
type _Declaration = tuple[str, cst.Assign, cst.Assign | cst.ImportFrom, cst.Module]


class ConvertTypeParameters(PythonRefactoring[PythonCstNode]):
    """Add PEP 695 type parameters to the functions whose signatures use a module-level TypeVar, ParamSpec or TypeVarTuple.

    The name may be declared in this module or imported from another one with a top-level `from X import NAME`. The
    declaration and the import stay. Methods of a class generic over the name are left unchanged, and so is a function
    that also uses a declaration the refusal rules reject, so no function mixes legacy and PEP 695 type parameters.
    Bounds, constraints and `default=` are carried over, defaulted ones last.

    Attributes:
        min_python: Minimum Python version the target codebase supports (default 3.12, where PEP 695 syntax exists).
        imported_declarations: The declarations of the names this module imports, each with the module declaring it.
        project_wide_imported_names: The names other files of the target project import from this module.

    """

    min_python: tuple[int, int] = MIN_SUPPORTED_PYTHON
    imported_declarations: Mapping[str, tuple[cst.Module, cst.Assign]] = {}
    project_wide_imported_names: frozenset[str] = frozenset()

    def __init__(self, file: Path, tree: PythonCstNode | None = None) -> None:
        """Prepare the recipe for file, parsed with the CST backend unless tree is that parse already."""
        super().__init__(file, PythonCstNode, tree)

    def run(self) -> None:
        """Convert every function that can be converted, then commit the result if anything changed.

        Each name a function uses becomes an Outcome with its kind: changed if converted, else with its UnsafeReason. A
        converted name that a generic class still uses has USED_IN_GENERIC_CLASS too.
        """
        root = self.root
        module = root.translation_unit.atu

        statuses: _Statuses = ({}, {}, {})
        results, reasons, _ = statuses
        convertible, generic_classes_by_name, blocked = self._plan_conversions(root, module, statuses)

        # One self.replace() per function: a function using two converted names would otherwise get two
        # rewrites of the same node, which the rewriter rejects as conflicting.
        new_params: dict[int, tuple[PythonCstNode, list[tuple[str, bool]]]] = {}
        for name, (param, candidates) in convertible.items():
            allowed = [function for function in candidates if id(function) not in blocked]
            if not allowed:
                mark_unsafe(results, reasons, name, UnsafeReason.SHARES_FUNCTION_WITH_UNCONVERTIBLE)
                continue
            for function in allowed:
                new_params.setdefault(id(function), (function, []))[1].append(param)
            results[name] = "fixed"

        for function, params in new_params.values():
            self._add_type_params(function, params)

        self._report_generic_class_leftovers(statuses, generic_classes_by_name)
        self.outcomes = outcomes_of(*statuses)
        if any(outcome.changed for outcome in self.outcomes):
            self.commit()

    def _plan_conversions(
        self, root: PythonCstNode, module: cst.Module, statuses: _Statuses
    ) -> tuple[dict[str, tuple[tuple[str, bool], list[PythonCstNode]]], dict[str, list[PythonCstNode]], set[int]]:
        """Return what each declaration that can be converted needs, marking in statuses the ones that can't.

        Returns {name: ((type parameter text, has default), functions to convert)}, {name: classes generic over it}
        and the ids of the functions a refused declaration also uses, which must stay unchanged.
        """
        results, reasons, kinds = statuses
        convertible: dict[str, tuple[tuple[str, bool], list[PythonCstNode]]] = {}
        generic_classes_by_name: dict[str, list[PythonCstNode]] = {}
        blocked: set[int] = set()
        for name, decl_stmt, binding, declaring_module in self._declarations(module):
            kinds[name] = type_param_constructor_name(decl_stmt)
            uses = uses_of(root, name, binding)
            signature_users = {id(function) for use in uses if (function := signature_function(use)) is not None}
            owners = (owning_function(use, signature_users) for use in uses)
            functions = list(dict.fromkeys(function for function in owners if function is not None))
            if not functions:
                continue

            classes = generic_classes(uses)
            # TODO(FrancescoPezzella): convert a class with the name in a base (`class Box(Base[T])`) to
            #  `class Box[T](Base[T])`, still refusing `covariant=`.
            #  https://github.com/TNO/Renaissance.Py/issues/279
            # Maybe ruff's UP046 could take over one day, if it handles bases other than `Generic`:
            # https://github.com/astral-sh/ruff/issues/29481
            in_generic_class = [function for function in functions if self._is_inside(function, classes)]
            candidates = [function for function in functions if function not in in_generic_class]
            if not candidates:
                if in_generic_class:
                    mark_unsafe(results, reasons, name, UnsafeReason.USED_IN_GENERIC_CLASS)
                continue
            reason = conversion_refusal(decl_stmt, self.min_python)
            if reason is None and binding is not decl_stmt:
                reason = imported_conversion_refusal(module, name, decl_stmt, self.project_wide_imported_names)
            if reason is not None:
                mark_unsafe(results, reasons, name, reason)
                blocked.update(id(function) for function in candidates)
                continue

            convertible[name] = ((type_param_text(decl_stmt, declaring_module), declared_default(decl_stmt) is not None), candidates)
            generic_classes_by_name[name] = classes
        return convertible, generic_classes_by_name, blocked

    def _declarations(self, module: cst.Module) -> Iterator[_Declaration]:
        """Yield the module's own declarations, then those of imported_declarations it imports without `as`.

        An own declaration hides an imported one of the same name.
        """
        own = find_type_param_declarations(module)
        for name, decl_stmt in own.items():
            yield name, decl_stmt, decl_stmt, module
        for statement in module_statements(module):
            if not isinstance(statement, cst.ImportFrom) or isinstance(statement.names, cst.ImportStar):
                continue
            for alias in statement.names:
                name = alias.evaluated_name
                if alias.asname is None and name in self.imported_declarations and name not in own:
                    declaring_module, decl_stmt = self.imported_declarations[name]
                    yield name, decl_stmt, statement, declaring_module

    @staticmethod
    def _report_generic_class_leftovers(statuses: _Statuses, generic_classes_by_name: dict[str, list[PythonCstNode]]) -> None:
        """Add USED_IN_GENERIC_CLASS to the reasons of statuses for each "fixed" name a generic class still uses."""
        results, reasons, _ = statuses
        for name, classes in generic_classes_by_name.items():
            if classes and results.get(name) == "fixed":
                reasons[name] = UnsafeReason.USED_IN_GENERIC_CLASS

    @staticmethod
    def _is_inside(node: PythonCstNode, containers: Sequence[PythonCstNode]) -> bool:
        """Return True if one of containers encloses node."""
        current = node.parent
        while current is not None:
            if any(current is container for container in containers):
                return True
            current = current.parent
        return False

    def _add_type_params(self, function: PythonCstNode, params: list[tuple[str, bool]]) -> None:
        """Add params, given as (text, has_default), to function's PEP 695 type parameters.

        A function without a bracket gets one after its name; an existing bracket is rebuilt with params after its own,
        defaulted ones last, which drops its comments and line breaks.
        """
        node = cast("cst.FunctionDef", function.node)
        unit = function.translation_unit
        existing = node.type_parameters
        if existing is None:
            self.replace(
                node.name.value + type_params_bracket(params), unit.wrappers[node.name], include_whitespace=False, include_comments=False
            )
            return
        # TODO(FrancescoPezzella): rebuilding the existing bracket drops its comments and line breaks.
        #  https://github.com/TNO/Renaissance.Py/issues/279
        current = [
            (unit.atu.code_for_node(param.with_changes(comma=cst.MaybeSentinel.DEFAULT)), param.default is not None)
            for param in existing.params
        ]
        self.replace(type_params_bracket([*current, *params]), unit.wrappers[existing], include_whitespace=False, include_comments=False)
