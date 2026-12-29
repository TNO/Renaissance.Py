# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that turns module-level `if TYPE_CHECKING:` import blocks into PEP 810 lazy imports."""

import builtins
lazy from collections.abc import Sequence
lazy from pathlib import Path

from renaissance.integrations.python.ast.cst_names import names_bound
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.import_edits import IMPORT, TYPE_CHECKING_BLOCKS, add_imports_at_top, top_of_module
from renaissance.recipes.python_refactoring import PythonRefactoring, captured, comment_after
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree.ast_rewriter import ASTRewriter
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern

PEP_810_MINIMUM = (3, 15)
# The imports that PEP 810 does not allow to be lazy.
NEVER_LAZY_IMPORTS = ("from $module import *", "from __future__ import $$names")


class TypeCheckingToLazy(PythonRefactoring[PythonCstNode]):
    """Replace each module-level `if TYPE_CHECKING:` or `if False:` block that only holds imports by them, made lazy.

    The imports take the place of the block, or move to the top of the module if E402 of ruff would report them there.

    A block stays unchanged when it has an `else` or `elif`, holds a statement that is not an import, a star import
    or a `__future__` import, imports a name that a builtin or an earlier statement already binds, or is not at module
    level. A file that starts with a UTF-8 byte order mark stays unchanged too.
    """

    def __init__(self, file: Path) -> None:
        """Prepare the recipe for file."""
        super().__init__(file, PythonCstNode)

    def run(self) -> None:
        """Rewrite every eligible block, then commit the result.

        Each import statement directly in a module-level block becomes an Outcome, with an UnsafeReason if its block stays.
        """
        self.outcomes = []
        # `$$others` is empty for a block without `else`, and also holds an `elif`.
        blocks = [self.pattern_factory.create_statements(f"{text}\nelse:\n    $$others") for text in TYPE_CHECKING_BLOCKS]
        end_of_top = len(top_of_module(self))
        at_top: list[PatternMatch] = []
        below: list[tuple[PythonCstNode, PatternMatch]] = []
        for position, statement in enumerate(self.body):
            for match in (match for block in blocks for match in match_pattern([statement], block, recursive=False)):
                if not self._can_convert(match, position):
                    continue
                if position < end_of_top:
                    at_top.append(match)
                else:
                    below.append((statement, match))
        # Edits at the same place are applied in the order of the calls, so the imports that move come first.
        if below:
            add_imports_at_top(self, "\n".join([self._take_out(statement, block) for statement, block in below]))
        for block in at_top:
            self.replace("$$includes", block, include_comments=False, transforms={"$$includes": _make_lazy})
        self.commit()

    def _can_convert(self, block: PatternMatch, position: int) -> bool:
        """Return whether block, the statement of the module at position, can be replaced by its imports made lazy.

        Either way, add an Outcome for each import statement directly in it.
        """
        statements = block.expansions["$$includes"]
        reason = self._reason_to_keep(statements, block.expansions["$$others"], position)
        for statement in statements:
            if self._matches(statement, IMPORT):
                self.record(_without_lazy(statement), reason)
        return reason is None

    def _take_out(self, statement: PythonCstNode, block: PatternMatch) -> str:
        """Queue the removal of statement, which block matches, and return its imports made lazy.

        The comment on the last line of statement goes along with the imports.
        """
        comment = comment_after(captured(block, "$$includes")[-1])
        self.remove([statement, *comment], include_comments=False)
        rewriter = ASTRewriter(statement)
        rewriter.replace("$$includes", block, include_comments=False, transforms={"$$includes": _make_lazy})
        return "  ".join([rewriter.apply_to_string(), *(node.signature for node in comment)])

    def _reason_to_keep(self, statements: Sequence[PythonCstNode], others: Sequence[PythonCstNode], position: int) -> UnsafeReason | None:
        """Return why the block at position in the module has to stay, or None if it can be replaced.

        The block holds statements, and others in its `else` or `elif`.
        """
        if self.has_byte_order_mark:
            return UnsafeReason.FILE_HAS_BYTE_ORDER_MARK
        if others:
            return UnsafeReason.BLOCK_HAS_ELSE
        if not all(self._matches(statement, IMPORT) for statement in statements):
            return UnsafeReason.OTHER_CODE_IN_BLOCK
        if any(self._matches(statement, never_lazy) for statement in statements for never_lazy in NEVER_LAZY_IMPORTS):
            return UnsafeReason.IMPORT_NEVER_LAZY
        if names_bound(statements) & self._names_bound_before(position):
            return UnsafeReason.NAME_ALREADY_BOUND
        return None

    def _matches(self, statement: PythonCstNode, pattern: str) -> bool:
        """Return whether statement itself matches pattern."""
        return bool(match_pattern([statement], self.pattern_factory.create_statements(pattern), recursive=False))

    def _names_bound_before(self, position: int) -> set[str]:
        """Return the builtins and the names bound by the statements of the module before the one at position."""
        return names_bound(self.body[:position]) | set(dir(builtins))


def _without_lazy(statement: PythonCstNode) -> str:
    """Return the code of an import statement without the `lazy` keyword."""
    return statement.signature.removeprefix("lazy").lstrip()


def _make_lazy(statement: str) -> str:
    """Return the import statement with the `lazy` keyword in front, unless it already starts with it."""
    return statement if statement.startswith("lazy ") else f"lazy {statement}"
