# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Find, read and rewrite the declaration of a TypeVar/ParamSpec/TypeVarTuple: `NAME = TypeVar(...)`."""

import builtins
from typing import cast
lazy from collections.abc import Collection, Iterable
lazy from pathlib import Path

import libcst as cst

from renaissance.utils.cst_utils import module_statements, names_read_by
from renaissance.utils.import_resolution import AnyImportFrom, import_from_module, resolve_project_module

_CONSTRUCTORS = frozenset({"TypeVar", "ParamSpec", "TypeVarTuple"})


def _is_type_param_call(value: cst.BaseExpression) -> bool:
    """Return True if `value` is a call to TypeVar/ParamSpec/TypeVarTuple."""
    return isinstance(value, cst.Call) and isinstance(value.func, cst.Name) and value.func.value in _CONSTRUCTORS


def find_type_param_declarations(module: cst.Module) -> dict[str, cst.Assign]:
    """Find every module-level "NAME = TypeVar/ParamSpec/TypeVarTuple(...)" declaration."""
    declarations: dict[str, cst.Assign] = {}
    for statement in module_statements(module):
        if isinstance(statement, cst.Assign) and _is_type_param_call(statement.value):
            for target in statement.targets:
                if isinstance(target.target, cst.Name):
                    declarations[target.target.value] = statement
    return declarations


class ImportedDeclarations:
    """The declarations the files of a project import from each other, reading each origin file once."""

    def __init__(self, project_root: Path, excluded: Collection[Path]) -> None:
        """Resolve imports under project_root, and ignore the declarations of the files in excluded."""
        self._project_root = project_root
        self._excluded = excluded
        self._origins: dict[Path, tuple[cst.Module, dict[str, cst.Assign]]] = {}

    def of(self, file: Path) -> dict[str, tuple[cst.Module, cst.Assign]]:
        """Return the declarations `file` imports from other files of the project, each with the module declaring it.

        Only a top-level `from X import NAME` without `as` counts, where X resolves under the project root to a file
        that is not excluded and declares NAME at module level. An origin that can't be read or parsed declares nothing.
        An origin is read the first time a file imports from it, so a later change to it is not seen.
        """
        declarations: dict[str, tuple[cst.Module, cst.Assign]] = {}
        for statement in module_statements(cst.parse_module(file.read_bytes())):
            if not isinstance(statement, AnyImportFrom) or isinstance(statement.names, cst.ImportStar):
                continue
            origin = resolve_project_module(file, self._project_root, import_from_module(statement), len(statement.relative))
            if origin is None or origin in self._excluded:
                continue
            if origin not in self._origins:
                self._origins[origin] = _declarations_of(origin)
            module, origin_declarations = self._origins[origin]
            for alias in statement.names:
                name = alias.evaluated_name
                if alias.asname is None and name in origin_declarations:
                    declarations[name] = (module, origin_declarations[name])
        return declarations


def _declarations_of(file: Path) -> tuple[cst.Module, dict[str, cst.Assign]]:
    """Return file's module and its declarations; an empty module and none if file can't be read or parsed."""
    try:
        module = cst.parse_module(file.read_bytes())
    # TODO(FrancescoPezzella): libcst raises CSTLogicError on an implicit concatenation of t-strings, like `t"a" t"b"`,
    #  which is valid code.
    #  https://github.com/Instagram/LibCST/issues/1485
    except OSError, cst.ParserSyntaxError, cst.CSTLogicError:
        return cst.Module(body=[]), {}
    return module, find_type_param_declarations(module)


def _call(decl_stmt: cst.Assign) -> cst.Call:
    """Return the TypeVar/ParamSpec/TypeVarTuple call a declaration assigns."""
    return cast("cst.Call", decl_stmt.value)


def _positional_arguments(call: cst.Call) -> list[cst.Arg]:
    """Return the call's positional arguments, `*args` included."""
    return [argument for argument in call.args if argument.keyword is None and argument.star != "**"]


def _keyword_value(call: cst.Call, keyword: str) -> cst.BaseExpression | None:
    """Return the value the call passes as `keyword=`, or None if it passes none."""
    return next((argument.value for argument in call.args if argument.keyword is not None and argument.keyword.value == keyword), None)


def type_param_constructor_name(decl_stmt: cst.Assign) -> str:
    """Return the name of the call a declaration uses, e.g. "TypeVar" for `T = TypeVar("T")`."""
    return cast("cst.Name", _call(decl_stmt).func).value


def declared_default(decl_stmt: cst.Assign) -> cst.BaseExpression | None:
    """Return the value a legacy declaration passes as `default=` (PEP 696), or None if it passes none."""
    return _keyword_value(_call(decl_stmt), "default")


def declaration_argument_names(decl_stmt: cst.Assign) -> set[str]:
    """Return the non-builtin names a declaration's arguments use, e.g. {"Shape"} for `TypeVar("T", bound=Shape)`.

    The first positional argument (the type parameter's own name) is skipped; a string argument is read as a
    forward reference (`bound="Shape"`). A string that isn't a valid expression contributes no names.
    """
    call = _call(decl_stmt)
    keyword_arguments = [argument for argument in call.args if argument.keyword is not None or argument.star == "**"]
    names: set[str] = set()
    for argument in [*_positional_arguments(call)[1:], *keyword_arguments]:
        expression = argument.value
        if isinstance(expression, cst.SimpleString | cst.ConcatenatedString) and isinstance(text := expression.evaluated_value, str):
            try:
                expression = cst.parse_expression(text)
            except cst.ParserSyntaxError:
                continue
        names |= names_read_by(expression)
    return names - set(dir(builtins))


def type_param_text(decl_stmt: cst.Assign, module: cst.Module) -> str:
    """Return the PEP 695 type parameter equivalent to a legacy declaration from `module`, in its original formatting.

    E.g. `T = TypeVar("T", bound=int, default=int)` gives `T: int = int`. The bound or constraints of a TypeVar and
    `default=` are carried over. Every other argument is dropped, such as variance, `bound=` on a ParamSpec or
    TypeVarTuple, an unknown keyword or a `**mapping`.
    """
    call = _call(decl_stmt)
    constructor = type_param_constructor_name(decl_stmt)
    positional = _positional_arguments(call)
    name = cast("str", cast("cst.SimpleString", positional[0].value).evaluated_value)

    if constructor == "ParamSpec":
        text = f"**{name}"
    elif constructor == "TypeVarTuple":
        text = f"*{name}"
    else:
        text = name
        bound = _keyword_value(call, "bound")
        constraints = [f"{argument.star}{module.code_for_node(argument.value)}" for argument in positional[1:]]
        if bound is not None:
            text += f": {module.code_for_node(bound)}"
        elif constraints:
            # A single constraint keeps a trailing comma, or the parentheses would make it a bound.
            text += f": ({', '.join(constraints)}{',' if len(constraints) == 1 else ''})"

    default = declared_default(decl_stmt)
    if default is not None:
        text += f" = {module.code_for_node(default)}"
    return text


def type_params_bracket(params: Iterable[tuple[str, bool]]) -> str:
    """Return the `[...]` bracket for type parameters given as (text, has_default), with the defaulted ones last.

    The relative order within each group is kept. A non-default type parameter following a defaulted
    one is a SyntaxError.
    """
    ordered = sorted(params, key=lambda param: param[1])
    return f"[{', '.join(text for text, _ in ordered)}]"
