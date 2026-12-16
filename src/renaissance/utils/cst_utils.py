# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Helpers over the libcst tree of one module: its statements, the names they bind or read, and line comments."""

lazy from collections.abc import Iterator

import libcst as cst

from renaissance.utils.import_resolution import AnyImport, AnyImportFrom, imported_name


def module_statements(module: cst.Module) -> Iterator[cst.BaseSmallStatement | cst.BaseCompoundStatement]:
    """Yield the module's top-level statements in order, one per small statement of a line like `a = 1; b = 2`."""
    for statement in module.body:
        if isinstance(statement, cst.SimpleStatementLine):
            yield from statement.body
        else:
            yield statement


class _NameCollector(cst.CSTVisitor):
    """Collect the names an expression reads: every `Name` except an attribute's or a keyword argument's own name."""

    def __init__(self) -> None:
        """Start with no names collected."""
        super().__init__()
        self.names: set[str] = set()

    def visit_Name(self, node: cst.Name) -> None:  # noqa: N802 - libcst dispatches on this exact name
        """Record the name."""
        self.names.add(node.value)

    def visit_Attribute(self, node: cst.Attribute) -> bool:  # noqa: N802 - libcst dispatches on this exact name
        """Visit only the attribute's object: in `np.integer`, `integer` is not a name read here."""
        node.value.visit(self)
        return False

    def visit_Arg(self, node: cst.Arg) -> bool:  # noqa: N802 - libcst dispatches on this exact name
        """Visit only the argument's value, not the keyword it is passed as."""
        node.value.visit(self)
        return False


def names_read_by(node: cst.CSTNode) -> set[str]:
    """Return every name `node` reads, built-ins included; attribute names and keyword argument names are not reads."""
    collector = _NameCollector()
    node.visit(collector)
    return collector.names


def runtime_module_names(module: cst.Module) -> set[str]:
    """Return the names the module's top-level statements bind when it runs.

    Imports, classes, functions, `type` aliases and assignments with a value count. A name bound only inside a block,
    such as `if TYPE_CHECKING:` or a function body, does not, and neither does `from x import *`.
    """
    names: set[str] = set()
    for statement in module_statements(module):
        if isinstance(statement, AnyImportFrom) and not isinstance(statement.names, cst.ImportStar):
            names.update(imported_name(alias) for alias in statement.names)
        elif isinstance(statement, AnyImport):
            # `import a.b` binds `a`.
            names.update(alias.evaluated_alias or alias.evaluated_name.split(".")[0] for alias in statement.names)
        elif isinstance(statement, cst.ClassDef | cst.FunctionDef | cst.TypeAlias):
            names.add(statement.name.value)
        elif isinstance(statement, cst.Assign):
            for target in statement.targets:
                names |= _target_names(target.target)
        elif isinstance(statement, cst.AnnAssign) and statement.value is not None:
            names |= _target_names(statement.target)
    return names


def _target_names(target: cst.BaseExpression) -> set[str]:
    """Return the names an assignment target binds: a name, or the names in a tuple or list target."""
    if isinstance(target, cst.Name):
        return {target.value}
    if isinstance(target, cst.Tuple | cst.List):
        return set[str]().union(*(_target_names(element.value) for element in target.elements))
    return set()


def trailing_of_sole_statement(module: cst.Module, statement: cst.BaseSmallStatement) -> cst.TrailingWhitespace | None:
    """Return the whitespace and comment trailing the line of statement in module, or None if the line holds others."""
    for line in module.body:
        if isinstance(line, cst.SimpleStatementLine) and len(line.body) == 1 and line.body[0] is statement:
            return line.trailing_whitespace
    return None
