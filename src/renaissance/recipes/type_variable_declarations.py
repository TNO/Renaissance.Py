# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The check of the declaration of a type variable, such as `T = TypeVar("T")`, that the typing recipes share."""

from renaissance.recipes.python_refactoring import PythonRefactoring, captured
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree.match_finder import match_pattern
from renaissance.utils.ast_utils import traverse
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode

CONSTRUCTOR_IMPORTS = ("from typing import $$names", "from typing_extensions import $$names")


def reason_to_keep_declaration(
    recipe: PythonRefactoring[PythonCstNode], declaration: PythonCstNode, constructor: PythonCstNode
) -> UnsafeReason | None:
    """Return why recipe cannot use declaration, which assigns a call of constructor to a name, or None if it can."""
    if recipe.has_byte_order_mark:
        return UnsafeReason.FILE_HAS_BYTE_ORDER_MARK
    definitions = constructor.references
    if not definitions or not all(_imports_from_typing(recipe, definition.node, constructor.name) for definition in definitions):
        return UnsafeReason.CONSTRUCTOR_NOT_FROM_TYPING
    return UnsafeReason.ARGUMENT_RUNS_CODE if _argument_runs_code(declaration) else None


def _imports_from_typing(recipe: PythonRefactoring[PythonCstNode], definition: PythonCstNode, name: str) -> bool:
    """Return whether definition imports name from typing or typing_extensions, without `as`."""
    patterns = (recipe.pattern_factory.create_statements(text) for text in CONSTRUCTOR_IMPORTS)
    matches = (match for pattern in patterns for match in match_pattern([definition], pattern, recursive=False))
    return any(imported.signature == name for match in matches for imported in captured(match, "$$names"))


def _argument_runs_code(declaration: PythonCstNode) -> bool:
    """Return whether an argument in declaration, which is a call itself, calls something, unpacks something or binds a name."""
    nodes = list(traverse(declaration))
    calls = [node for node in nodes if node.parser_kind == "Call"]
    unpacks = any(node.parser_kind == "Arg" and node.signature.startswith("*") for node in nodes)
    return len(calls) > 1 or unpacks or any(node.parser_kind == "NamedExpr" for node in nodes)
