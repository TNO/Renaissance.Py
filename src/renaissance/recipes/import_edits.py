# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Edits that add an import to the module of a recipe."""

import ast
import itertools
lazy from collections.abc import Sequence

from renaissance.recipes.type_checking_to_lazy import TYPE_CHECKING_BLOCKS
from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode
lazy from renaissance.recipes.python_refactoring import PythonRefactoring


def add_future_annotations(recipe: PythonRefactoring) -> None:
    """Queue the import of annotations from `__future__` as first statement, unless the module already has it."""
    if not any(_imports(statement.node, "__future__", "annotations") for statement in recipe.body):
        target = _first_statement(recipe.body)
        recipe.insert_before("from __future__ import annotations\n\n", [target], include_whitespace=False, include_comments=False)


def add_type_checking_import(recipe: PythonRefactoring, statement: str) -> None:
    """Queue the import statement at the end of the first `if TYPE_CHECKING:` block of the module.

    Without such a block, or with its content on the line of the `if`, a new block is added after the first group of
    imports, or before the first statement if there are no imports. `TYPE_CHECKING` is imported if that group does not.
    """
    last_include = _last_include(recipe)
    if last_include is not None:
        recipe.insert_after(f"\n{statement}", [last_include], include_whitespace=False, include_comments=True)
        return
    block = f"if TYPE_CHECKING:\n    {statement}"
    imports = _first_imports(recipe.body)
    if any(_imports(node.node, "typing", "TYPE_CHECKING") for node in imports):
        recipe.insert_after(f"\n\n{block}", [imports[-1]], include_whitespace=False, include_comments=True)
        return
    block = f"from typing import TYPE_CHECKING\n\n{block}"
    if imports:
        recipe.insert_after(f"\n{block}", [imports[-1]], include_whitespace=False, include_comments=True)
    else:
        recipe.insert_before(f"{block}\n\n", [_first_statement(recipe.body)], include_whitespace=False, include_comments=False)


def _last_include(recipe: PythonRefactoring) -> PythonRstNode | None:
    """Return the last statement of the first `if TYPE_CHECKING:` block whose content is not on the line of the `if`."""
    for block in (block for block in TYPE_CHECKING_BLOCKS if "TYPE_CHECKING" in block):
        for match in match_pattern(recipe.body, recipe.pattern_factory.create_statements(block), recursive=False):
            includes = match.expansions["$$includes"]
            if includes[0].node.lineno > match.nodes[0].node.lineno:
                return includes[-1]
    return None


def _first_statement(body: Sequence[PythonRstNode]) -> PythonRstNode:
    """Return the first statement of body that is not its docstring."""
    match body[0].node:
        case ast.Expr(value=ast.Constant(value=str())):
            return body[1]
        case _:
            return body[0]


def _first_imports(body: Sequence[PythonRstNode]) -> list[PythonRstNode]:
    """Return the first group of consecutive import statements in body."""
    rest = itertools.dropwhile(lambda statement: not _is_import(statement), body)
    return list(itertools.takewhile(_is_import, rest))


def _is_import(statement: PythonRstNode) -> bool:
    """Return whether statement is an import."""
    return isinstance(statement.node, (ast.Import, ast.ImportFrom))


def _imports(statement: ast.AST, module: str, name: str) -> bool:
    """Return whether statement is `from module import name`, also among other names."""
    return (
        isinstance(statement, ast.ImportFrom)
        and statement.module == module
        and any(alias.name == name and alias.asname is None for alias in statement.names)
    )
