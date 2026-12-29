# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Edits that add an import to the module of a recipe on the CST backend."""

import itertools
from functools import partial
lazy from collections.abc import Sequence

from renaissance.recipes.python_refactoring import PythonRefactoring, captured, comment_after
from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode

# `if False:` is the older form of `if TYPE_CHECKING:`, with the same meaning at runtime.
TYPE_CHECKING_BLOCKS = (
    "if TYPE_CHECKING:\n    $$includes",
    "if typing.TYPE_CHECKING:\n    $$includes",
    "if False:\n    $$includes",
)

# Matches every import statement, also one with `from` or `lazy`.
IMPORT = "import $$names"

# The other statements that E402 of ruff allows above an import: these compound ones, and an assignment to a name like `__all__`.
COMPOUND_AT_TOP = {"If", "Try", "TryStar", "With"}
ASSIGNMENTS = ("$name = $value", "$name: $type = $value")


def imports_name(recipe: PythonRefactoring[PythonCstNode], statement: PythonCstNode, module: str, name: str) -> bool:
    """Return whether statement is `from module import name`, also among other names, but not `name as other`."""
    pattern = recipe.pattern_factory.create_statements(f"from {module} import $$names")
    matches = match_pattern([statement], pattern, recursive=False)
    return any(alias.signature == name for match in matches for alias in captured(match, "$$names"))


def add_future_annotations(recipe: PythonRefactoring[PythonCstNode]) -> None:
    """Queue the import of annotations from `__future__` as first statement, unless the module already has it."""
    if not any(imports_name(recipe, statement, "__future__", "annotations") for statement in recipe.body):
        target = _first_statement(recipe.body)
        recipe.insert_before("from __future__ import annotations\n\n", [target], include_whitespace=False, include_comments=False)


def add_type_checking_import(recipe: PythonRefactoring[PythonCstNode], statement: str) -> None:
    """Queue the import statement at the end of the first `if TYPE_CHECKING:` block of the module.

    Without such a block, or with its content on the line of the `if`, a new block is added after the first group of
    imports, or before the first statement if there are no imports. `TYPE_CHECKING` is imported if that group does not.
    """
    last_include = _last_include(recipe)
    if last_include is not None:
        recipe.insert_after(f"\n{statement}", [last_include], include_whitespace=False, include_comments=True)
        return
    block = f"if TYPE_CHECKING:\n    {statement}"
    imports = _first_imports(recipe)
    if any(imports_name(recipe, node, "typing", "TYPE_CHECKING") for node in imports):
        recipe.insert_after(f"\n\n{block}", [imports[-1]], include_whitespace=False, include_comments=True)
        return
    block = f"from typing import TYPE_CHECKING\n\n{block}"
    if imports:
        recipe.insert_after(f"\n{block}", [imports[-1]], include_whitespace=False, include_comments=True)
    else:
        recipe.insert_before(f"{block}\n\n", [_first_statement(recipe.body)], include_whitespace=False, include_comments=False)


def top_of_module(recipe: PythonRefactoring[PythonCstNode]) -> list[PythonCstNode]:
    """Return the statements at the top of the module, up to the first one below which E402 of ruff reports an import."""
    start = 1 if _has_docstring(recipe.body) else 0
    rest = itertools.takewhile(lambda statement: _allows_import_below(recipe, statement), recipe.body[start:])
    return [*recipe.body[:start], *rest]


def add_imports_at_top(recipe: PythonRefactoring[PythonCstNode], imports: str) -> None:
    """Queue imports below the last import at the top of the module, or before the first statement if there is none."""
    present = [statement for statement in top_of_module(recipe) if _is_import(recipe, statement)]
    if present:
        # `include_comments` would also skip the other code in `import os; x = 1  # one`.
        last = [present[-1], *comment_after(present[-1])]
        recipe.insert_after(f"\n{imports}", last, include_whitespace=False, include_comments=False)
    else:
        recipe.insert_before(f"{imports}\n", [_first_statement(recipe.body)], include_whitespace=False, include_comments=False)


def _allows_import_below(recipe: PythonRefactoring[PythonCstNode], statement: PythonCstNode) -> bool:
    """Return whether E402 of ruff allows an import below statement."""
    patterns = [recipe.pattern_factory.create_statements(text) for text in ASSIGNMENTS]
    matches = [match for pattern in patterns for match in match_pattern([statement], pattern, recursive=False)]
    names = [name.signature for match in matches for name in captured(match, "$name")]
    is_dunder = any(name.startswith("__") and name.endswith("__") for name in names)
    return is_dunder or statement.parser_kind in COMPOUND_AT_TOP or _is_import(recipe, statement)


def _is_import(recipe: PythonRefactoring[PythonCstNode], statement: PythonCstNode) -> bool:
    """Return whether statement is an import."""
    return bool(match_pattern([statement], recipe.pattern_factory.create_statements(IMPORT), recursive=False))


def _last_include(recipe: PythonRefactoring[PythonCstNode]) -> PythonCstNode | None:
    """Return the last statement of the first `if TYPE_CHECKING:` block whose content is not on the line of the `if`."""
    for text in (text for text in TYPE_CHECKING_BLOCKS if "TYPE_CHECKING" in text):
        pattern = recipe.pattern_factory.create_statements(text)
        for block in recipe.body:
            for match in match_pattern([block], pattern, recursive=False):
                includes = captured(match, "$$includes")
                header = block.signature.encode()[: includes[0].offset - block.offset]
                # A condition over several lines has line breaks too, so the import itself has to be first on its line.
                if b"\n" in header and not header.rpartition(b"\n")[2].strip():
                    return includes[-1]
    return None


def _first_statement(body: Sequence[PythonCstNode]) -> PythonCstNode:
    """Return the first statement of body that is not its docstring."""
    return body[1] if _has_docstring(body) else body[0]


def _has_docstring(body: Sequence[PythonCstNode]) -> bool:
    """Return whether the first statement of body is a docstring."""
    expressions = body[0].children if body and body[0].parser_kind == "Expr" else []
    # A bytes literal is a SimpleString too, but not a docstring.
    return any(node.parser_kind == "SimpleString" and isinstance(node.properties["value"], str) for node in expressions)


def _first_imports(recipe: PythonRefactoring[PythonCstNode]) -> list[PythonCstNode]:
    """Return the first group of consecutive import statements in the module of recipe."""
    is_import = partial(_is_import, recipe)
    return list(itertools.takewhile(is_import, itertools.dropwhile(lambda statement: not is_import(statement), recipe.body)))
