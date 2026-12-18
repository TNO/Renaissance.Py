# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Utility helpers for source positions, node representations and the names a node binds."""

import ast
lazy from collections.abc import Sequence


def convert(line_starts: Sequence[int], line_nr: int, col: int) -> int:
    """Return the byte offset of line line_nr, counted from 1, and byte column col.

    The line_starts are the byte offsets where each line begins, followed by the length of the source. Line 0, of a
    node without a position, counts as the first line. A line past the last one gives 0.
    """
    if line_nr >= len(line_starts):
        return 0
    return line_starts[max(line_nr - 1, 0)] + col


def bound_names(node: ast.AST) -> set[str]:
    """Return the names that node itself binds, such as those of an assignment, a parameter, an import or a capture.

    Names bound by the nodes inside node, such as the parameters of a function, are left out.
    """
    match node:
        case ast.Import(names=aliases) | ast.ImportFrom(names=aliases):
            return {alias.asname or alias.name.partition(".")[0] for alias in aliases}
        case (
            ast.Name(id=name, ctx=ast.Store())
            | ast.arg(arg=name)
            | ast.FunctionDef(name=name)
            | ast.AsyncFunctionDef(name=name)
            | ast.ClassDef(name=name)
            | ast.TypeVar(name=name)
            | ast.ParamSpec(name=name)
            | ast.TypeVarTuple(name=name)
            | ast.ExceptHandler(name=str(name))
            | ast.MatchAs(name=str(name))
            | ast.MatchStar(name=str(name))
            | ast.MatchMapping(rest=str(name))
        ):
            return {name}
        case _:
            return set()


def to_str(node) -> str:
    """AI: Return the node's signature if it has one, otherwise its string representation."""
    if hasattr(node, "signature"):
        return node.signature
    return str(node)
