# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that modernizes legacy TypeVar/ParamSpec/TypeVarTuple usage to PEP 695 syntax."""

from pathlib import Path

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.convert_type_parameters import MIN_SUPPORTED_PYTHON, ConvertTypeParameters
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters
from renaissance.syntax_tree import ASTProcessor


class TypeParameterCheck(PythonRefactoring[PythonCstNode]):
    """Modernize legacy TypeVar/ParamSpec/TypeVarTuple usage in a Python file to PEP 695 syntax.

    Runs ConvertTypeParameters and RemoveOrphanedTypeParameters on the file, in that order.
    The file is parsed once; RemoveOrphanedTypeParameters takes the tree ConvertTypeParameters left, which a commit
    parses again.

    Attributes:
        min_python: Minimum Python version the target codebase supports (default 3.12, where PEP 695 syntax exists).
        project_wide_imported_names: Names other project files import from this file; never removed.

    """

    min_python: tuple[int, int] = MIN_SUPPORTED_PYTHON
    project_wide_imported_names: frozenset[str] = frozenset()

    def __init__(self, file: Path, tree: PythonCstNode | None = None) -> None:
        """Prepare the recipe for file, parsed with the CST backend unless tree is that parse already."""
        super().__init__(file, PythonCstNode, tree)

    def run(self) -> None:
        """Run the two recipes in order, the second on the tree the first left, and take over the tree the second leaves.

        Outcomes holds theirs, in that order. With in_memory, neither writes the file.
        """
        path = Path(self.filename)
        convert = ConvertTypeParameters(path, self.root)
        convert.in_memory = self.in_memory
        convert.min_python = self.min_python
        convert.run()
        remove = RemoveOrphanedTypeParameters(path, convert.root)
        remove.in_memory = self.in_memory
        remove.project_wide_imported_names = self.project_wide_imported_names
        remove.run()
        # The root and its rewriter can only be set together, by the constructor of ASTProcessor.
        ASTProcessor.__init__(self, remove.root, self.factory, self.in_memory)
        self.outcomes = [*convert.outcomes, *remove.outcomes]
