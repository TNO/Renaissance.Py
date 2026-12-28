# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Command that modernises the type hints of a project with all typing recipes, and cleans up after them with ruff.

Example:
    python -m rejuvenation.migration_type_recipes ./project --py 3.12 --ignore ruff-format --exclude tests --report report.md

"""

import argparse
import logging
import re
from enum import StrEnum
from pathlib import Path
from typing import NamedTuple
lazy from collections.abc import Callable, Sequence

from termcolor import cprint

from rejuvenation.migration_report import MigrationReport, RuleResult, error_summary
from renaissance.project.project_scanner import PythonScanner
from renaissance.project.python_project import PythonProject
from renaissance.recipes.convert_type_parameters import ConvertTypeParameters
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters
from renaissance.recipes.self_type import SelfType
from renaissance.recipes.type_checking_to_lazy import PEP_810_MINIMUM, TypeCheckingToLazy
from renaissance.utils.ruff_utils import RuffCleanup
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode
lazy from renaissance.recipes.outcome import Outcome
lazy from renaissance.recipes.python_refactoring import PythonRefactoring

_LOGGER = logging.getLogger(__name__)

PEP_695_MINIMUM = (3, 12)
FILE_FAILED = 3


class Rule(StrEnum):
    """A part of the migration that can be chosen, in the order in which they run."""

    SELF_TYPE = "self-type"
    PEP695 = "pep695"
    ORPHANS = "orphans"
    PRIVATE_NAMES = "private-names"
    LAZY_IMPORTS = "lazy-imports"
    RUFF_IMPORTS = "ruff-imports"
    RUFF_FORMAT = "ruff-format"


class _Step(NamedTuple):
    """A rule that runs a recipe.

    Attributes:
        rule: The rule.
        summary: What it does, in the form of RuleResult.summary.
        recipe: Creates the recipe for a file.
        subject: Matches text that every file has in which the recipe can find something.
        minimum: The oldest Python version that supports the code the recipe writes.

    """

    rule: Rule
    summary: str
    recipe: Callable[[Path], PythonRefactoring[PythonCstNode]]
    subject: str
    minimum: tuple[int, int] = PEP_695_MINIMUM


_TYPE_PARAMETER_LIST = r"\b(?:def|class)[\s\\]+[^\s\\(:\[]+[\s\\]*\["
# In this order, each recipe also handles what the ones before it leave behind.
_STEPS = (
    _Step(Rule.SELF_TYPE, "Use Self in {} method|", SelfType, rf"TypeVar|{_TYPE_PARAMETER_LIST}"),
    _Step(Rule.PEP695, "Use type parameters in {} function|", ConvertTypeParameters, "TypeVar|ParamSpec"),
    _Step(Rule.ORPHANS, "Remove {} unused type parameter declaration|", RemoveOrphanedTypeParameters, "TypeVar|ParamSpec"),
    _Step(Rule.PRIVATE_NAMES, "Rename {} private type parameter|", PrivateTypeParameterCheck, _TYPE_PARAMETER_LIST),
    _Step(Rule.LAZY_IMPORTS, "Make {} import| lazy", TypeCheckingToLazy, r"TYPE_CHECKING|\bif(?:[\s\\(]|#.*\n)+False", PEP_810_MINIMUM),
)


class Migration:
    """Runs the chosen rules on files of a project."""

    def __init__(self, files: Sequence[Path], root: Path, min_python: tuple[int, int], rules: set[Rule]) -> None:
        """Prepare to run rules on files, which belong to the project under root that supports min_python and later.

        Raises:
            RuntimeError: If rules has one that needs ruff, and ruff cannot run in the project.

        """
        # No other recipe runs on a file on which one failed.
        self._errors: dict[Path, Exception] = {}
        self._before = {file: file.read_bytes() for file in files}
        self._min_python = min_python
        self._rules = rules
        self._root = root
        self._project = PythonProject(root)
        self._cleanup = RuffCleanup(root, files if rules & {Rule.RUFF_IMPORTS, Rule.RUFF_FORMAT} else [], min_python)

    def run(self) -> MigrationReport:
        """Run the recipe of each chosen rule that min_python allows on all files, clean up the changed files, and report."""
        results: list[RuleResult] = []
        for step in _STEPS:
            if step.rule in self._rules and self._min_python >= step.minimum:
                outcomes = {file: self._run_step(step, file) for file in self._before}
                results.append(RuleResult(step.rule, step.summary, outcomes))
        changed = [file for file, content in self._before.items() if file.read_bytes() != content]
        ruff_error = self._clean_up(changed)
        return MigrationReport(self._root, self._min_python, len(self._before), changed, self._errors, results, ruff_error)

    def _clean_up(self, files: Sequence[Path]) -> RuntimeError | None:
        """Run the chosen ruff rules on files, and return the error if ruff fails."""
        try:
            if Rule.RUFF_IMPORTS in self._rules:
                self._cleanup.fix_imports(files, self._project.uses_elsewhere)
            if Rule.RUFF_FORMAT in self._rules:
                self._cleanup.format(files)
        except RuntimeError as error:
            return error
        return None

    def _run_step(self, step: _Step, file: Path) -> list[Outcome]:
        """Run the recipe of step on file if it can find something there, and return its outcomes.

        If the recipe fails, record that and undo its changes.
        """
        content = file.read_bytes()
        if file in self._errors or not re.search(step.subject, content.decode(errors="replace")):
            return []
        try:
            recipe = step.recipe(file)
            if isinstance(recipe, (SelfType, ConvertTypeParameters)):
                recipe.min_python = self._min_python
            if isinstance(recipe, RemoveOrphanedTypeParameters):
                recipe.project = self._project
            recipe.run()
        except Exception as error:
            _LOGGER.debug("%s failed", file, exc_info=True)
            self._errors[file] = error
            # A file that cannot be written has not changed.
            if file.read_bytes() != content:
                file.write_bytes(content)
            return []
        return recipe.outcomes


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


def _rules(text: str) -> list[Rule]:
    """Return the rules in text, which are separated by commas.

    Raises:
        argparse.ArgumentTypeError: If one of them does not exist.

    """
    names = text.split(",")
    for name in names:
        if name not in list(Rule):
            message = f"unknown rule {name!r}, expected some of: {', '.join(Rule)}"
            raise argparse.ArgumentTypeError(message)
    return [Rule(name) for name in names]


def _parser() -> argparse.ArgumentParser:
    """Return the parser of the command line."""
    parser = argparse.ArgumentParser(description="Modernise the type hints of a Python project.")
    parser.add_argument("path", type=Path, help="the Python file or the directory to modernise")
    parser.add_argument("--py", type=_python_version, required=True, metavar="VERSION", help="the oldest Python version it supports")
    names = ", ".join(Rule)
    parser.add_argument("--select", type=_rules, action="extend", metavar="RULES", help=f"run only these rules (default: {names})")
    parser.add_argument("--ignore", type=_rules, action="extend", metavar="RULES", default=[], help="do not run these rules")
    parser.add_argument(
        "--exclude",
        type=lambda text: text.split(","),
        action="extend",
        metavar="PATHS",
        default=[],
        help="do not change these files and directories, relative to path",
    )
    parser.add_argument("--report", type=Path, metavar="FILE", help="write what changed, and what did not and why, to this Markdown file")
    return parser


def _chosen_rules(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> set[Rule]:
    """Return the rules to run; one of --select that needs a newer Python version than --py is an error of parser."""
    rules = set(arguments.select or Rule) - set(arguments.ignore)
    for step in _STEPS:
        if arguments.select and step.rule in rules and arguments.py < step.minimum:
            parser.error(f"{step.rule} needs --py {'.'.join(map(str, step.minimum))} or higher")
    return rules


def _chosen_files(parser: argparse.ArgumentParser, arguments: argparse.Namespace) -> list[Path]:
    """Return the Python files to modernise; a path that does not exist, or that is another file, is an error of parser."""
    path: Path = arguments.path.resolve()
    if not path.is_dir() and not (path.is_file() and path.suffix == ".py"):
        parser.error(f"not a directory or a Python file: {arguments.path}")
    directory = path if path.is_dir() else path.parent
    excluded = [(directory / name).resolve() for name in arguments.exclude]
    for name, target in zip(arguments.exclude, excluded, strict=True):
        if not target.exists():
            parser.error(f"no such file or directory: {name}")
    # A link can lead to an excluded file, to one outside directory, or to one that is found without it too.
    files = sorted({Path(file).resolve() for file in PythonScanner(str(path)).find_sources()}) if path.is_dir() else [path]
    return [file for file in files if file.is_relative_to(directory) and not any(file.is_relative_to(target) for target in excluded)]


def main(argv: Sequence[str] | None = None) -> int:
    """Migrate the path in argv, or in the command line without argv, and print what happened.

    That is which files changed or failed, a commit message and how much was left unchanged. With `--report`, a file has
    the details. Returns 0, or FILE_FAILED if a recipe failed on a file or ruff failed after them. A wrong argument exits with 2.
    """
    parser = _parser()
    arguments = parser.parse_args(argv)
    rules = _chosen_rules(parser, arguments)
    files = _chosen_files(parser, arguments)
    report_file: Path | None = arguments.report
    if report_file is not None and (report_file.suffix != ".md" or report_file.is_dir() or not report_file.parent.is_dir()):
        parser.error(f"not a Markdown file in an existing directory: {report_file}")
    try:
        migration = Migration(files, _project_root(arguments.path.resolve()), arguments.py, rules)
    except RuntimeError as error:
        parser.error(str(error))
    cprint(f"Files to check: {len(files)}")
    report = migration.run()
    for file in report.changed:
        cprint(f"{file} changed", "green")
    for file, error in report.errors.items():
        cprint(f"{file} failed: {error_summary(error)}", "red")
    if report.ruff_error:
        cprint(error_summary(report.ruff_error), "red")
    if report.commit_message:
        cprint(f"\n{report.commit_message}")
    if report.left_count:
        cprint(f"Left unchanged: {report.left_count}, with the reasons in {report_file or 'the file of --report'}", "yellow")
    if report_file is not None:
        report_file.write_text(report.to_markdown(), newline="\n")
    return FILE_FAILED if report.errors or report.ruff_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
