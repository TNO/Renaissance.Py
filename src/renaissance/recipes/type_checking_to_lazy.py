# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that turns module-level `if TYPE_CHECKING:` import blocks into PEP 810 lazy imports."""

import builtins
import symtable
lazy from collections.abc import Sequence
lazy from pathlib import Path

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.syntax_tree.match_finder import match_pattern

PEP_810_MINIMUM = (3, 15)

# `if False:` is the older form of `if TYPE_CHECKING:`, with the same meaning at runtime.
TYPE_CHECKING_BLOCKS = (
    "if TYPE_CHECKING:\n    $$includes",
    "if typing.TYPE_CHECKING:\n    $$includes",
    "if False:\n    $$includes",
)

# Matches every import statement, also one with `from` or `lazy`.
IMPORT = "import $$names"
# The imports that PEP 810 does not allow to be lazy.
NEVER_LAZY_IMPORTS = ("from $module import *", "from __future__ import $$names")


class TypeCheckingToLazy(PythonRefactoring[PythonCstNode]):
    """Replace each module-level `if TYPE_CHECKING:` or `if False:` block that only holds imports by them, made lazy.

    A block stays unchanged when it has an `else` or `elif`, holds a statement that is not an import, a star import
    or a `__future__` import, imports a name that a builtin or an earlier statement already binds, or is not at module
    level. A file that starts with a UTF-8 byte order mark stays unchanged too.

    Attributes:
        lazy_imports: The number of import statements in the blocks that run() replaced.

    """

    lazy_imports: int = 0

    def __init__(self, file: Path) -> None:
        """Prepare the recipe for file."""
        super().__init__(file, PythonCstNode)

    def run(self) -> None:
        """Rewrite every eligible block, then commit the result."""
        self.lazy_imports = 0
        # The rewriter would replace the wrong text, because the offsets of the nodes count the mark.
        if self.body and self.body[0].translation_unit.content.startswith("\ufeff"):
            return
        blocks = [self.pattern_factory.create_statements(text) for text in TYPE_CHECKING_BLOCKS]
        for position, statement in enumerate(self.body):
            for match in (match for block in blocks for match in match_pattern([statement], block, recursive=False)):
                imports = match.expansions["$$includes"]
                if self._can_be_lazy(imports) and not _bound_names(imports) & self._names_bound_before(position):
                    self.replace("$$includes", match, include_comments=False, transforms={"$$includes": _make_lazy})
                    self.lazy_imports += len(imports)
        self.commit()

    def _can_be_lazy(self, statements: Sequence[PythonCstNode]) -> bool:
        """Return whether every statement is an import that PEP 810 allows to be lazy."""
        create = self.pattern_factory.create_statements
        imports = match_pattern(statements, create(IMPORT), recursive=False)
        never_lazy = (match_pattern(statements, create(text), recursive=False) for text in NEVER_LAZY_IMPORTS)
        return len(imports) == len(statements) and not any(never_lazy)

    def _names_bound_before(self, position: int) -> set[str]:
        """Return the builtins and the names bound by the statements of the module before the one at position."""
        return _bound_names(self.body[:position]) | set(dir(builtins))


def _bound_names(statements: Sequence[PythonCstNode]) -> set[str]:
    """Return the names that module-level statements bind: for `import a.b` that is `a`."""
    source = "\n".join(statement.signature for statement in statements)
    symbols = symtable.symtable(source, "<module>", "exec").get_symbols()
    return {symbol.get_name() for symbol in symbols if symbol.is_assigned() or symbol.is_imported()}


def _make_lazy(statement: str) -> str:
    """Return the import statement with the `lazy` keyword in front, unless it already starts with it."""
    return statement if statement.startswith("lazy ") else f"lazy {statement}"
