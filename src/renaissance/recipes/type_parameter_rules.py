# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The reasons a TypeVar/ParamSpec/TypeVarTuple is left unconverted, and the rules that decide them."""

from dataclasses import dataclass
from enum import StrEnum
lazy from collections.abc import Callable, Iterable

from libcst.codemod import CodemodContext
from libcst.codemod.visitors import GatherExportsVisitor
lazy import libcst as cst

from renaissance.recipes.outcome import Outcome
from renaissance.recipes.type_parameter_declarations import declaration_argument_names, declared_default
from renaissance.utils.cst_utils import runtime_module_names

PEP_696_MINIMUM = (3, 13)
DOCS_BASE_URL = "https://tno.github.io/Renaissance.Py/user/features/typing-modernisation/"


class UnsafeReason(StrEnum):
    """Every distinct, permanent reason a TypeVar/ParamSpec/TypeVarTuple candidate is left unconverted or keeps its private name.

    Each member has a matching documented rule under DOCS_BASE_URL - see UNSAFE_RULES.
    """

    PEP696_VERSION_GATE = "pep696_version_gate"
    DECLARED_TYPEVAR_EXPORTED = "declared_typevar_exported"
    USED_IN_GENERIC_CLASS = "used_in_generic_class"
    SHARES_FUNCTION_WITH_UNCONVERTIBLE = "shares_function_with_unconvertible"
    IMPORTED_ELSEWHERE_IN_PROJECT = "imported_elsewhere_in_project"
    NEW_NAME_NOT_FREE = "new_name_not_free"
    USE_NOT_RENAMEABLE = "use_not_renameable"
    READ_BY_DECORATOR_OR_DEFAULT = "read_by_decorator_or_default"
    TYPE_NAME_NOT_IN_IMPORTER = "type_name_not_in_importer"


@dataclass(frozen=True)
class UnsafeRule:
    """A short human-readable explanation for one UnsafeReason."""

    message: str


UNSAFE_RULES: dict[UnsafeReason, UnsafeRule] = {
    UnsafeReason.PEP696_VERSION_GATE: UnsafeRule(
        "declares a `default=` (PEP 696), which needs the target's minimum Python to be 3.13+",
    ),
    UnsafeReason.DECLARED_TYPEVAR_EXPORTED: UnsafeRule(
        "exported via `__all__`",
    ),
    UnsafeReason.USED_IN_GENERIC_CLASS: UnsafeRule(
        "only used inside a class that is generic over it",
    ),
    UnsafeReason.SHARES_FUNCTION_WITH_UNCONVERTIBLE: UnsafeRule(
        "every function using it also uses a type variable that can't be converted",
    ),
    UnsafeReason.IMPORTED_ELSEWHERE_IN_PROJECT: UnsafeRule(
        "imported directly by another file in the target project",
    ),
    UnsafeReason.NEW_NAME_NOT_FREE: UnsafeRule(
        "name without its leading underscore is already used in the function or class, or is not a valid name",
    ),
    UnsafeReason.USE_NOT_RENAMEABLE: UnsafeRule(
        "a use of it is written in a form the tool can't rewrite, e.g. an annotation split over concatenated strings",
    ),
    UnsafeReason.READ_BY_DECORATOR_OR_DEFAULT: UnsafeRule(
        "read by a decorator or parameter default of the function or class",
    ),
    UnsafeReason.TYPE_NAME_NOT_IN_IMPORTER: UnsafeRule(
        "imported, and its bound, constraints or default use a name this file does not import or define at runtime",
    ),
}


@dataclass(frozen=True)
class RefusalRule[**P]:
    """One reason to refuse a type parameter, and the check that decides whether it applies.

    Attributes:
        reason: What the report says when the check refuses.
        refuses: Return True if the reason applies to the arguments the rule's stage passes.

    """

    reason: UnsafeReason
    refuses: Callable[P, bool]


def _first_refusal[**P](rules: Iterable[RefusalRule[P]], *args: P.args, **kwargs: P.kwargs) -> UnsafeReason | None:
    """Return the reason of the first rule that refuses, or None if none does."""
    return next((rule.reason for rule in rules if rule.refuses(*args, **kwargs)), None)


def _needs_newer_python(declaration: cst.Assign, min_python: tuple[int, int]) -> bool:
    """Return True if the declaration has a `default=` (PEP 696) and min_python is below the 3.13 that introduced it."""
    return declared_default(declaration) is not None and min_python < PEP_696_MINIMUM


def _is_exported(module: cst.Module, name: str, _project_wide_imported_names: frozenset[str]) -> bool:
    """Return True if the module lists `name` in `__all__`, assigned, annotated or extended with `+=`.

    `__all__.extend(...)` and `__all__.append(...)` are not read.
    """
    exports = GatherExportsVisitor(CodemodContext())
    module.visit(exports)
    return name in exports.explicit_exported_objects


def _is_imported_elsewhere(_module: cst.Module, name: str, project_wide_imported_names: frozenset[str]) -> bool:
    """Return True if another file in the target project imports `name` directly, regardless of `__all__`."""
    return name in project_wide_imported_names


def _uses_a_name_missing_from_importer(importer: cst.Module, declaration: cst.Assign) -> bool:
    """Return True if the declaration's arguments use a name the importer does not bind at runtime."""
    return not declaration_argument_names(declaration) <= runtime_module_names(importer)


# Each stage reports the first rule that refuses, so the order is the order of precedence. Commenting out
# a rule switches it off; the rules a pipeline step enforces by its own structure are not listed here
# (USED_IN_GENERIC_CLASS, SHARES_FUNCTION_WITH_UNCONVERTIBLE).
CONVERSION_RULES: tuple[RefusalRule[[cst.Assign, tuple[int, int]]], ...] = (
    RefusalRule(UnsafeReason.PEP696_VERSION_GATE, _needs_newer_python),
)
IMPORTED_CONVERSION_RULES: tuple[RefusalRule[[cst.Module, cst.Assign]], ...] = (
    RefusalRule(UnsafeReason.TYPE_NAME_NOT_IN_IMPORTER, _uses_a_name_missing_from_importer),
)
_IMPORTED_ELSEWHERE = RefusalRule(UnsafeReason.IMPORTED_ELSEWHERE_IN_PROJECT, _is_imported_elsewhere)
REMOVAL_RULES: tuple[RefusalRule[[cst.Module, str, frozenset[str]]], ...] = (
    RefusalRule(UnsafeReason.DECLARED_TYPEVAR_EXPORTED, _is_exported),
    _IMPORTED_ELSEWHERE,
)


def imported_conversion_refusal(
    importer: cst.Module, name: str, declaration: cst.Assign, project_wide_imported_names: frozenset[str]
) -> UnsafeReason | None:
    """Return None if `importer` can turn its import of `name`, declared by `declaration`, into a PEP 695 type parameter.

    Otherwise return why not. `project_wide_imported_names` holds the names other files of the target project import
    from `importer`, which must keep those imports. conversion_refusal applies too.
    """
    return _first_refusal((_IMPORTED_ELSEWHERE,), importer, name, project_wide_imported_names) or _first_refusal(
        IMPORTED_CONVERSION_RULES, importer, declaration
    )


def conversion_refusal(declaration: cst.Assign, min_python: tuple[int, int]) -> UnsafeReason | None:
    """Return None if `declaration` can become a PEP 695 type parameter on a target with `min_python`, else why not."""
    return _first_refusal(CONVERSION_RULES, declaration, min_python)


def is_safe_to_remove(
    module: cst.Module,
    name: str,
    project_wide_imported_names: frozenset[str],
) -> UnsafeReason | None:
    """Return None if this file's own binding of `name` may be removed, else the reason it may not.

    `project_wide_imported_names` holds the names other files of the target project import from this one.
    """
    return _first_refusal(REMOVAL_RULES, module, name, project_wide_imported_names)


def mark_unsafe(results: dict[str, str], reasons: dict[str, UnsafeReason], name: str, reason: UnsafeReason) -> None:
    """Record `name` as unsafe with `reason` in both `results` (status) and `reasons` (why)."""
    results[name] = "unsafe"
    reasons[name] = reason


def outcomes_of(results: dict[str, str], reasons: dict[str, UnsafeReason], kinds: dict[str, str]) -> list[Outcome]:
    """Return an Outcome per name of results, changed if it is "fixed", with its reason and its kind."""
    return [Outcome(name, changed=status == "fixed", reason=reasons.get(name), kind=kinds.get(name)) for name, status in results.items()]
