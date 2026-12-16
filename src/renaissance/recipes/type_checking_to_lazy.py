# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that turns module-level `if TYPE_CHECKING:` import blocks into PEP 810 lazy imports."""

import ast
import builtins
import itertools
import symtable
from typing import NamedTuple
lazy from collections.abc import Sequence

from renaissance.recipes.outcome import Outcome
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
lazy from renaissance.integrations.python.ast.factory import PythonPattern
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode

PEP_810_MINIMUM = (3, 15)

# `if False:` is the older form of `if TYPE_CHECKING:`, with the same meaning at runtime.
TYPE_CHECKING_BLOCKS = (
    "if TYPE_CHECKING:\n    $$includes",
    "if typing.TYPE_CHECKING:\n    $$includes",
    "if False:\n    $$includes",
)

# PEP 810 allows every import to be lazy, except a star import and a `__future__` import.
IMPORTS = ("import $$names", "lazy import $$names")
FROM_IMPORTS = ("from $module import $$names", "lazy from $module import $$names")
STAR_IMPORT = "from $module import *"


class _ImportPatterns(NamedTuple):
    """The patterns of IMPORTS, FROM_IMPORTS and STAR_IMPORT."""

    imports: Sequence[Sequence[PythonPattern]]
    from_imports: Sequence[Sequence[PythonPattern]]
    star_import: Sequence[PythonPattern]


class TypeCheckingToLazy(PythonRefactoring):
    """Replace each module-level `if TYPE_CHECKING:` or `if False:` block that only holds imports by them, made lazy.

    A block stays unchanged when it has an `else` or `elif`, holds a statement that is not an import, a star import
    or a `__future__` import, imports a name that a builtin or an earlier statement already binds, or is not at module
    level.
    """

    def run(self) -> None:
        """Rewrite every eligible block, then commit the result.

        Each import statement of a rewritten block becomes a changed Outcome, without its `lazy` keyword.
        """
        self.outcomes = []
        create = self.pattern_factory.create_statements
        import_patterns = _ImportPatterns(
            imports=[create(text) for text in IMPORTS],
            from_imports=[create(text) for text in FROM_IMPORTS],
            star_import=create(STAR_IMPORT),
        )
        for block in TYPE_CHECKING_BLOCKS:
            for match in match_pattern(self.body, create(block), recursive=False):
                statements = match.expansions["$$includes"]
                if _can_be_lazy_block(statements, self.body, import_patterns):
                    self.replace("$$includes", match, include_comments=False, transforms={"$$includes": _make_lazy})
                    self.outcomes += [Outcome(_without_lazy(statement.node), changed=True) for statement in statements]
        self.commit()


def _can_be_lazy_block(
    statements: Sequence[PythonRstNode],
    module_body: Sequence[PythonRstNode],
    import_patterns: _ImportPatterns,
) -> bool:
    """Return whether each statement can be a lazy import and none imports a name already bound.

    The statements are the content of one of the blocks in module_body.
    """
    imports = [statement.node for statement in statements if _can_be_lazy(statement, import_patterns)]
    if len(imports) != len(statements):
        return False
    bound = _names_bound_before(imports[0], [statement.node for statement in module_body])
    return not bound & _imported_names(imports)


def _imported_names(imports: Sequence[ast.AST]) -> set[str]:
    """Return the names that import statements bind: for `import a.b` that is `a`."""
    aliases = [alias for node in imports if isinstance(node, ast.Import | ast.ImportFrom) for alias in node.names]
    return {alias.asname or alias.name.split(".")[0] for alias in aliases}


def _names_bound_before(node: ast.AST, module_body: Sequence[ast.AST]) -> set[str]:
    """Return the builtins and the names bound by the statements of module_body before the one that holds node."""
    earlier = itertools.takewhile(lambda statement: node not in ast.walk(statement), module_body)
    source = "\n".join(ast.unparse(statement) for statement in earlier)
    symbols = symtable.symtable(source, "<module>", "exec").get_symbols()
    return {symbol.get_name() for symbol in symbols if symbol.is_assigned() or symbol.is_imported()} | set(dir(builtins))


def _can_be_lazy(statement: PythonRstNode, import_patterns: _ImportPatterns) -> bool:
    """Return whether statement is an import that PEP 810 allows to be lazy: any import except star and `__future__`."""

    def matches(pattern: Sequence[PythonPattern]) -> Sequence[PatternMatch]:
        """Return the matches of pattern on statement alone."""
        return match_pattern([statement], pattern, recursive=False)

    if matches(import_patterns.star_import):
        return False
    modules = [match["$module"] for pattern in import_patterns.from_imports for match in matches(pattern)]
    return any(matches(pattern) for pattern in import_patterns.imports) or any(module != "__future__" for module in modules)


def _without_lazy(statement: ast.AST) -> str:
    """Return the import statement as text, without the `lazy` keyword."""
    text = ast.unparse(statement)
    return text.removeprefix("lazy ")


def _make_lazy(statement: str) -> str:
    """Return the import statement with the `lazy` keyword in front, unless it already starts with it."""
    return statement if statement.startswith("lazy ") else f"lazy {statement}"
