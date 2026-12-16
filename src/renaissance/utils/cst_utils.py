# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Helpers over the libcst tree of one module: its top-level statements and the comment trailing a line."""

lazy from collections.abc import Iterator

import libcst as cst


def module_statements(module: cst.Module) -> Iterator[cst.BaseSmallStatement | cst.BaseCompoundStatement]:
    """Yield the module's top-level statements in order, one per small statement of a line like `a = 1; b = 2`."""
    for statement in module.body:
        if isinstance(statement, cst.SimpleStatementLine):
            yield from statement.body
        else:
            yield statement


def trailing_of_sole_statement(module: cst.Module, statement: cst.BaseSmallStatement) -> cst.TrailingWhitespace | None:
    """Return the whitespace and comment trailing the line of statement in module, or None if the line holds others."""
    for line in module.body:
        if isinstance(line, cst.SimpleStatementLine) and len(line.body) == 1 and line.body[0] is statement:
            return line.trailing_whitespace
    return None
