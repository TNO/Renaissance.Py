# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that modernizes legacy TypeVar/ParamSpec/TypeVarTuple usage to PEP 695 syntax."""

from pathlib import Path

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.convert_type_parameters import MIN_SUPPORTED_PYTHON, ConvertTypeParameters
from renaissance.recipes.localize_type_parameters import LocalizeTypeParameters
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters


class TypeParameterCheck(PythonRefactoring[PythonCstNode]):
    """Modernize legacy TypeVar/ParamSpec/TypeVarTuple usage in a Python file to PEP 695 syntax.

    Runs LocalizeTypeParameters, ConvertTypeParameters and RemoveOrphanedTypeParameters on the file, in that order.
    The file is parsed once; each recipe takes the tree of the one before, which a commit parses again.

    Attributes:
        min_python: Minimum Python version the target codebase supports (default 3.12, where PEP 695 syntax exists).
        project_wide_imported_names: Names other project files import from this file; never removed.
        project_root: Root that absolute imports resolve from; the file's own directory if None.
        ignore_localize_origins: Absolute paths of files whose declarations are never copied into their importers.
        localize_imports: When False, no declaration is copied into the files importing it.

    """

    min_python: tuple[int, int] = MIN_SUPPORTED_PYTHON
    project_wide_imported_names: frozenset[str] = frozenset()
    project_root: Path | None = None
    ignore_localize_origins: frozenset[Path] = frozenset()
    localize_imports: bool = True

    def __init__(self, file: Path, tree: PythonCstNode | None = None) -> None:
        """Prepare the recipe for file, parsed with the CST backend unless tree is that parse already."""
        super().__init__(file, PythonCstNode, tree)

    def run(self) -> None:
        """Run the three recipes in order, each on the tree the one before left; outcomes holds theirs, in that order."""
        path = Path(self.filename)
        localize = LocalizeTypeParameters(path, self.typed_root)
        localize.project_root = self.project_root
        localize.ignore_localize_origins = self.ignore_localize_origins
        localize.localize_imports = self.localize_imports
        localize.run()
        convert = ConvertTypeParameters(path, localize.typed_root)
        convert.min_python = self.min_python
        convert.run()
        remove = RemoveOrphanedTypeParameters(path, convert.typed_root)
        remove.project_wide_imported_names = self.project_wide_imported_names
        remove.run()
        self.outcomes = [*localize.outcomes, *convert.outcomes, *remove.outcomes]
