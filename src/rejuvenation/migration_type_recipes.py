# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Command that modernises the type hints of a project with all typing recipes, and cleans up after them with ruff.

Example:
    python -m rejuvenation.migration_type_recipes ./project --py 3.12

"""

import argparse
import logging
import re
from pathlib import Path
from typing import NamedTuple
lazy from collections.abc import Callable, Sequence

from termcolor import cprint

from renaissance.project.project_scanner import PythonScanner
from renaissance.project.python_project import PythonProject
from renaissance.recipes.convert_type_parameters import ConvertTypeParameters
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters
from renaissance.recipes.self_type import SelfType
from renaissance.recipes.type_checking_to_lazy import PEP_810_MINIMUM, TypeCheckingToLazy
from renaissance.utils.ruff_utils import RuffCleanup
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode
lazy from renaissance.recipes.python_refactoring import PythonRefactoring

_LOGGER = logging.getLogger(__name__)

PEP_695_MINIMUM = (3, 12)
FILE_FAILED = 3


class _Step(NamedTuple):
    """A recipe of the migration.

    Attributes:
        recipe: Creates the recipe for a file.
        subject: Matches text that every file has in which the recipe can find something.
        minimum: The oldest Python version that supports the code the recipe writes.

    """

    recipe: Callable[[Path], PythonRefactoring[PythonCstNode]]
    subject: str
    minimum: tuple[int, int] = PEP_695_MINIMUM


_TYPE_PARAMETER_LIST = r"\b(?:def|class)[\s\\]+\w+[\s\\]*\["
# In this order, each recipe also handles what the ones before it leave behind.
_STEPS = (
    _Step(SelfType, rf"TypeVar|{_TYPE_PARAMETER_LIST}"),
    _Step(ConvertTypeParameters, "TypeVar|ParamSpec"),
    _Step(RemoveOrphanedTypeParameters, "TypeVar|ParamSpec"),
    _Step(PrivateTypeParameterCheck, _TYPE_PARAMETER_LIST),
    _Step(TypeCheckingToLazy, r"TYPE_CHECKING|\bif[\s\\(]+False", PEP_810_MINIMUM),
)


class Migration:
    """Runs all typing recipes on files of a project.

    Attributes:
        errors: The error of each file on which a recipe failed; no other recipe runs on such a file.

    """

    def __init__(self, files: Sequence[Path], root: Path, min_python: tuple[int, int]) -> None:
        """Prepare to migrate files, which belong to the project under root that supports min_python and later.

        Raises:
            RuntimeError: If ruff cannot run in the project.

        """
        self.errors: dict[Path, Exception] = {}
        self._before = {file: file.read_bytes() for file in files}
        self._min_python = min_python
        self._project = PythonProject(root)
        self._cleanup = RuffCleanup(root, files, min_python)

    @property
    def changed(self) -> list[Path]:
        """Return the files that differ from what they were before the migration."""
        return [file for file, content in self._before.items() if file.read_bytes() != content]

    def run(self) -> None:
        """Run each recipe that min_python allows on all files, then clean up the changed files."""
        for step in _STEPS:
            if self._min_python >= step.minimum:
                for file in self._before:
                    self._run_step(step, file)
        self._cleanup.fix_imports(self.changed, self._project.uses_elsewhere)
        self._cleanup.format(self.changed)

    def _run_step(self, step: _Step, file: Path) -> None:
        """Run the recipe of step on file if it can find something there; if it fails, record that and undo its changes."""
        content = file.read_bytes()
        if file in self.errors or not re.search(step.subject, content.decode(errors="replace")):
            return
        try:
            recipe = step.recipe(file)
            if isinstance(recipe, (SelfType, ConvertTypeParameters)):
                recipe.min_python = self._min_python
            if isinstance(recipe, RemoveOrphanedTypeParameters):
                recipe.project = self._project
            recipe.run()
        except Exception as error:
            _LOGGER.debug("%s failed", file, exc_info=True)
            file.write_bytes(content)
            self.errors[file] = error


def _project_root(path: Path) -> Path:
    """Return the directory of the project that path belongs to.

    That is the repository around path, or else the nearest directory with a `pyproject.toml`. Without either, it is path
    itself, or its directory if path is a file.
    """
    directory = path if path.is_dir() else path.parent
    candidates = [directory, *directory.parents]
    marked = (candidate for marker in (".git", "pyproject.toml") for candidate in candidates if (candidate / marker).exists())
    return next(marked, directory)


def _python_version(text: str) -> tuple[int, int]:
    """Return the version in text, such as `3.12`.

    Raises:
        argparse.ArgumentTypeError: If text is not a version, or one without the syntax of PEP 695.

    """
    version = re.fullmatch(r"(\d+)\.(\d+)", text)
    if version is None or (int(version[1]), int(version[2])) < PEP_695_MINIMUM:
        message = f"expected 3.12 or higher, got {text!r}"
        raise argparse.ArgumentTypeError(message)
    return int(version[1]), int(version[2])


def main(argv: Sequence[str] | None = None) -> int:
    """Migrate the path in argv, or in the command line without argv, and print which files changed or failed.

    Returns 0, or FILE_FAILED if a recipe failed on a file. A wrong argument exits with 2.
    """
    parser = argparse.ArgumentParser(description="Modernise the type hints of a Python project.")
    parser.add_argument("path", type=Path, help="the Python file or the directory to modernise")
    parser.add_argument("--py", type=_python_version, required=True, metavar="VERSION", help="the oldest Python version it supports")
    arguments = parser.parse_args(argv)
    path: Path = arguments.path.resolve()
    if not path.is_dir() and not (path.is_file() and path.suffix == ".py"):
        parser.error(f"not a directory or a Python file: {arguments.path}")

    files = [Path(file) for file in PythonScanner(str(path)).find_sources()] if path.is_dir() else [path]
    try:
        migration = Migration(files, _project_root(path), arguments.py)
    except RuntimeError as error:
        parser.error(str(error))
    cprint(f"Modernising {len(files)} files.")
    migration.run()
    for file in migration.changed:
        cprint(f"{file} changed", "green")
    for file, error in migration.errors.items():
        cprint(f"{file} failed: {type(error).__name__}: {error}", "red")
    return FILE_FAILED if migration.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
