# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that turns module-level `if TYPE_CHECKING:` import blocks into PEP 810 lazy imports."""

import ast
lazy from collections.abc import Sequence

from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode

PEP_810_MINIMUM = (3, 15)

# `if False:` is the older form of `if TYPE_CHECKING:`, with the same meaning at runtime.
TYPE_CHECKING_BLOCKS = (
    "if TYPE_CHECKING:\n    $$includes",
    "if typing.TYPE_CHECKING:\n    $$includes",
    "if False:\n    $$includes",
)


class TypeCheckingToLazy(PythonRefactoring):
    """Replace each module-level `if TYPE_CHECKING:` or `if False:` block that only holds imports by them, made lazy.

    A block stays unchanged when it has an `else` or `elif`, holds a statement that is not an import, a star import
    or a `__future__` import, or is not at module level.

    Attributes:
        lazy_imports: The number of import statements in the blocks that run() replaced.

    """

    lazy_imports: int = 0

    def run(self) -> None:
        """Rewrite every eligible block, then commit the result."""
        self.lazy_imports = 0
        for block in TYPE_CHECKING_BLOCKS:
            pattern = self.pattern_factory.create_statements(block)
            for match in match_pattern(self.body, pattern, recursive=False):
                import_count = _lazy_import_count(match.expansions["$$includes"])
                if import_count:
                    self.replace("$$includes", match, include_comments=False, transforms={"$$includes": _make_lazy})
                    self.lazy_imports += import_count
        self.commit()


def _lazy_import_count(statements: Sequence[PythonRstNode]) -> int:
    """Return the number of statements, or 0 if one of them cannot be a lazy import."""
    return len(statements) if all(_can_be_lazy(statement) for statement in statements) else 0


# TODO(FrancescoPezzella): patterns cannot check this yet, e.g. `import $$names` does not match `import numpy as np`.
#  https://github.com/TNO/Renaissance.Py/issues/387
def _can_be_lazy(statement: PythonRstNode) -> bool:
    """Return whether statement is an import that PEP 810 allows to be lazy: any import except star and `__future__`."""
    node = statement.node
    if isinstance(node, ast.Import):
        return True
    return isinstance(node, ast.ImportFrom) and node.module != "__future__" and node.names[0].name != "*"


def _make_lazy(statement: str) -> str:
    """Return the import statement with the `lazy` keyword in front, unless it already starts with it."""
    return statement if statement.startswith("lazy ") else f"lazy {statement}"
