# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Edits that add an import to the module of a recipe on the CST backend."""

import itertools
lazy from collections.abc import Sequence

from renaissance.recipes.python_refactoring import PythonRefactoring, captured
from renaissance.recipes.type_checking_to_lazy import TYPE_CHECKING_BLOCKS
from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode

IMPORT = "import $$names"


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
    expressions = body[0].children if body[0].parser_kind == "Expr" else []
    # A bytes literal is a SimpleString too, but not a docstring.
    has_docstring = any(node.parser_kind == "SimpleString" and isinstance(node.properties["value"], str) for node in expressions)
    return body[1] if has_docstring else body[0]


def _first_imports(recipe: PythonRefactoring[PythonCstNode]) -> list[PythonCstNode]:
    """Return the first group of consecutive import statements in the module of recipe."""
    pattern = recipe.pattern_factory.create_statements(IMPORT)

    def is_import(statement: PythonCstNode) -> bool:
        """Return whether statement is an import."""
        return bool(match_pattern([statement], pattern, recursive=False))

    rest = itertools.dropwhile(lambda statement: not is_import(statement), recipe.body)
    return list(itertools.takewhile(is_import, rest))
