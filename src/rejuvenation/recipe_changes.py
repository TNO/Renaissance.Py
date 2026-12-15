# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Runs a recipe on a file and finds out what it changed, by comparing the file before and after."""

import ast
from collections import Counter
from dataclasses import dataclass
lazy from pathlib import Path

from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.self_type import SelfType
from renaissance.recipes.type_checking_to_lazy import TypeCheckingToLazy
from renaissance.recipes.type_parameter_rules import UnsafeReason


@dataclass(frozen=True)
class NameChanges:
    """What a recipe did to the names of one file.

    Attributes:
        statuses: Maps each name to "fixed" if the recipe changed it somewhere in the file, and to "unsafe" otherwise.
        reasons: Why a name is left in the file; a fixed name has a reason too if the recipe kept it somewhere.
        kinds: Maps each name to "TypeVar", "ParamSpec" or "TypeVarTuple".

    """

    statuses: dict[str, str]
    reasons: dict[str, UnsafeReason]
    kinds: dict[str, str]


def _private_type_parameters(path: Path) -> list[ast.type_param]:
    """Return the type parameters with a leading underscore that the functions and classes of a file declare."""
    return [
        type_parameter
        for node in ast.walk(ast.parse(path.read_bytes()))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        for type_parameter in node.type_params
        if _name(type_parameter).startswith("_")
    ]


def _name(type_parameter: ast.type_param) -> str:
    """Return the name that type_parameter declares."""
    match type_parameter:
        case ast.TypeVar(name=name) | ast.ParamSpec(name=name) | ast.TypeVarTuple(name=name):
            return name
        case _:
            message = f"unknown type parameter {type(type_parameter).__name__}"
            raise TypeError(message)


def rename_private_type_parameters(path: Path) -> NameChanges:
    """Run PrivateTypeParameterCheck on a file, and return what it did to each private type parameter name."""
    type_parameters = _private_type_parameters(path)
    PrivateTypeParameterCheck(path).run()
    before = Counter(map(_name, type_parameters))
    after = Counter(map(_name, _private_type_parameters(path)))
    return NameChanges(
        statuses={name: "fixed" if after[name] < count else "unsafe" for name, count in before.items()},
        reasons=dict.fromkeys(after, UnsafeReason.PRIVATE_NAME_KEPT),
        kinds={_name(type_parameter): type(type_parameter).__name__ for type_parameter in type_parameters},
    )


def _annotated_self_count(path: Path) -> int:
    """Return how many methods of a file annotate their first parameter, such as `self` or `cls`."""
    methods = [
        statement
        for node in ast.walk(ast.parse(path.read_bytes()))
        if isinstance(node, ast.ClassDef)
        for statement in node.body
        if isinstance(statement, ast.FunctionDef)
    ]
    first_parameters = [parameter for method in methods for parameter in [*method.args.posonlyargs, *method.args.args][:1]]
    return sum(parameter.annotation is not None for parameter in first_parameters)


def convert_methods_to_self(path: Path) -> int:
    """Run SelfType on a file, and return how many methods it converted, which lose the annotation of `self` or `cls`."""
    before = _annotated_self_count(path)
    SelfType(path).run()
    return before - _annotated_self_count(path)


def _module_lazy_import_count(path: Path) -> int:
    """Return how many lazy imports a file has at module level."""
    statements = ast.parse(path.read_bytes()).body
    return sum(isinstance(statement, ast.Import | ast.ImportFrom) and statement.is_lazy for statement in statements)


def make_imports_lazy(path: Path) -> int:
    """Run TypeCheckingToLazy on a file, and return how many imports it moved out of a block as lazy imports."""
    before = _module_lazy_import_count(path)
    TypeCheckingToLazy(path).run()
    return _module_lazy_import_count(path) - before
