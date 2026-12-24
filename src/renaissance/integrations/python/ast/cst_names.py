# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The variables in a PythonCstNode, and the expression in a string."""

import symtable
lazy from collections.abc import Sequence

import libcst
from libcst import (
    Arg,
    Attribute,
    ConcatenatedString,
    CSTLogicError,
    CSTNode,
    ImportAlias,
    ImportFrom,
    LazyImportFrom,
    MatchKeywordElement,
    Name,
    ParserSyntaxError,
    SimpleString,
)

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.utils.ast_utils import traverse


def variables(node: PythonCstNode) -> list[PythonCstNode]:
    """Return each name in node that stands for a variable, whether the code reads, binds or declares it.

    An attribute, a keyword, and the module and original name of an import are labels, not variables.
    """
    if isinstance(node.node, Name):
        return [node]
    label = _label_in(node.node)
    return [variable for child in node.children if child.node is not label for variable in variables(child)]


def expression_in_string(node: PythonCstNode) -> PythonCstNode | None:
    """Return a module with the expression that the value of a string holds, in square brackets, or None if it holds none."""
    if not isinstance(node.node, (ConcatenatedString, SimpleString)):
        return None
    value = node.node.evaluated_value
    if not isinstance(value, str):
        return None
    try:
        # Only a string can have space before its expression, as one over several lines does.
        libcst.parse_expression(value.lstrip())
        # Square brackets also allow an unpacked value, `*Ts`. The value can end with a comment, so the last one is on the next line.
        return PythonCstNode.load_from_text(f"[{value}\n]")
    except ParserSyntaxError, CSTLogicError, UnicodeEncodeError:
        return None


def names_used(node: PythonCstNode) -> set[str]:
    """Return the names of the variables in node, and of those in a string that holds an expression, such as an annotation."""
    names = {variable.name for variable in variables(node)}
    expressions = (expression_in_string(part) for part in traverse(node))
    return names.union(*(names_used(expression) for expression in expressions if expression))


def names_bound(statements: Sequence[PythonCstNode]) -> set[str]:
    """Return the names that module-level statements bind: for `import a.b` that is `a`."""
    source = "\n".join(statement.signature for statement in statements)
    symbols = symtable.symtable(source, "<module>", "exec").get_symbols()
    return {symbol.get_name() for symbol in symbols if symbol.is_assigned() or symbol.is_imported()}


def _label_in(node: CSTNode) -> CSTNode | None:
    """Return the child of node that is a name, but not one of a variable, or None if it has no such child."""
    match node:
        case Attribute():
            return node.attr
        case Arg():
            return node.keyword
        case MatchKeywordElement():
            return node.key
        case ImportFrom() | LazyImportFrom():
            return node.module
        case ImportAlias(asname=asname) if asname is not None:
            return node.name
        case _:
            return None
