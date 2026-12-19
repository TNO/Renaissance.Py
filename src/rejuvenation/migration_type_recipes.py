# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""CLI that modernises type parameters (TypeVar, ParamSpec, TypeVarTuple) to PEP 695 and Self, and typing-only imports to PEP 810.

Runs the rules chosen with --select and --ignore, all of them by default, on a file or directory: TypeParameterCheck,
SelfType, PrivateTypeParameterCheck, TypeCheckingToLazy from Python 3.15 on, and ruff. Reports which files were
modified and which need manual review.

Example:
    python src/rejuvenation/migration_type_recipes.py ./repo --py 3.12 --report review.md --exclude folder/types.py,tests

"""

import argparse
import logging
from collections import Counter
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import cached_property
from pathlib import Path
from urllib.parse import quote
lazy from collections.abc import Iterable, Sequence

import libcst as cst
from termcolor import cprint

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.project.project_scanner import PythonScanner
from renaissance.recipes.convert_type_parameters import MIN_SUPPORTED_PYTHON, ConvertTypeParameters
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters
from renaissance.recipes.self_type import SelfType
from renaissance.recipes.type_checking_to_lazy import PEP_810_MINIMUM, TypeCheckingToLazy
from renaissance.recipes.type_parameter_declarations import ImportedDeclarations, find_type_param_declarations
from renaissance.recipes.type_parameter_rules import DOCS_BASE_URL, UNSAFE_RULES, UnsafeReason
from renaissance.utils.cst_utils import module_statements
from renaissance.utils.import_resolution import AnyImportFrom, ProjectImportGraph
from renaissance.utils.ruff_utils import run_ruff_format, run_ruff_import_cleanup
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode
lazy from renaissance.recipes.outcome import Outcome
lazy from renaissance.recipes.python_refactoring import PythonRefactoring

_LOGGER = logging.getLogger(__name__)
_MAJOR_MINOR_PART_COUNT = 2
_TYPE_PARAM_KINDS = ("TypeVar", "ParamSpec", "TypeVarTuple")
_FIXED_DESCRIPTIONS = {
    "converted": "converted to PEP 695 in functions",
    "orphaned": "unused declaration removed",
    "renamed": "leading underscore removed",
}
_FIXED_NOTES = {
    "converted": (
        "PEP 695 (Python 3.12) declares type parameters in the function signature, "
        "so functions need no TypeVar, ParamSpec or TypeVarTuple declaration."
    ),
    "orphaned": "A TypeVar, ParamSpec or TypeVarTuple declaration that nothing uses is removed.",
    "renamed": "A PEP 695 type parameter is local to its function or class, so it needs no leading underscore to be private.",
}
_SELF_NOTE = "PEP 673 (Python 3.11) adds Self, which replaces a TypeVar that annotates self or cls and the return value of a method."
_LAZY_NOTE = (
    "PEP 810 (Python 3.15) lazy imports are loaded on first use, "
    "so imports needed only for annotations no longer need an if TYPE_CHECKING: block."
)
_RUFF_FORMAT_NOTE = "The modified files were formatted with ruff format, which also changes lines that were not modernised."
_CREDIT_LINE = "https://github.com/TNO/Renaissance.Py was used to make all changes."
_MAX_LISTED_NAMES = 10
_ALL = "ALL"


class Rule(StrEnum):
    """A step of the migration, chosen by name with --select and --ignore; listed in the order the steps run."""

    SELF_TYPE = "self-type"
    PEP695 = "pep695"
    ORPHANS = "orphans"
    PRIVATE_NAMES = "private-names"
    LAZY_IMPORTS = "lazy-imports"
    RUFF_IMPORTS = "ruff-imports"
    RUFF_FORMAT = "ruff-format"


_ALL_RULES = frozenset(Rule)
_RULE_DESCRIPTIONS = {
    Rule.SELF_TYPE: "replace a TypeVar that annotates self or cls by Self",
    Rule.PEP695: "convert TypeVar, ParamSpec and TypeVarTuple usage in functions to PEP 695 syntax",
    Rule.ORPHANS: "remove type parameter declarations that nothing uses",
    Rule.PRIVATE_NAMES: "drop the leading underscore of PEP 695 type parameters",
    Rule.LAZY_IMPORTS: "make the imports of TYPE_CHECKING blocks lazy (needs --py 3.15)",
    Rule.RUFF_IMPORTS: "remove unused imports and sort the imports of modified files (ruff F401, I001)",
    Rule.RUFF_FORMAT: "format modified files (ruff format)",
}


@dataclass
class FileReport:
    """Outcome of running the recipes against a single file; with an error, of those that finished before it."""

    path: Path
    result: dict[str, dict[str, str]]
    error: str | None
    reasons: dict[str, dict[str, set[UnsafeReason]]] | None = None
    kinds: dict[str, str] | None = None
    self_methods: int = 0
    lazy_imports: int = 0


@dataclass
class KindCount:
    """How many type parameters of one kind a run reported, and how many were fixed or need manual review."""

    reported: int = 0
    fixed: int = 0
    needs_review: int = 0


@dataclass(frozen=True)
class ExcludedPath:
    """An --exclude path as given, and the absolute paths of the Python files it stands for, links to them included."""

    path: Path
    files: frozenset[Path]
    is_directory: bool


@dataclass(frozen=True)
class Selection:
    """The rules to run, and the paths left untouched."""

    rules: frozenset[Rule] = _ALL_RULES
    excluded: tuple[ExcludedPath, ...] = ()

    @cached_property
    def excluded_files(self) -> frozenset[Path]:
        """Return the absolute paths of every file the excluded paths stand for."""
        return frozenset(file for excluded in self.excluded for file in excluded.files)


_DEFAULT_SELECTION = Selection()


def resolve_target_files(target: Path) -> list[Path]:
    """Return the .py files to process for `target`.

    A single .py file is returned as-is; a directory is scanned recursively with PythonScanner over
    the whole tree (no package_dirs allowlist), so any project layout works.
    """
    if target.is_file():
        return [target]
    return [Path(path) for path in PythonScanner(str(target)).find_sources()]


def _parse_py_version(text: str) -> tuple[int, int]:
    """Parse a "MAJOR.MINOR" string into a (major, minor) tuple for argparse's type=.

    Raises:
        argparse.ArgumentTypeError: If text is not in MAJOR.MINOR form or is below MIN_SUPPORTED_PYTHON.

    """
    parts = text.split(".")
    if len(parts) != _MAJOR_MINOR_PART_COUNT or not all(part.isdigit() for part in parts):
        message = f"expected MAJOR.MINOR (e.g. 3.12), got {text!r}"
        raise argparse.ArgumentTypeError(message)
    version = (int(parts[0]), int(parts[1]))
    if version < MIN_SUPPORTED_PYTHON:
        minimum = ".".join(map(str, MIN_SUPPORTED_PYTHON))
        message = f"expected {minimum} or higher, since PEP 695 syntax does not exist below it, got {text!r}"
        raise argparse.ArgumentTypeError(message)
    return version


def _parse_rules(text: str) -> list[str]:
    """Split a comma-separated list of rule names for argparse's type=; ALL stands for every rule.

    Raises:
        argparse.ArgumentTypeError: If a name is neither ALL nor a Rule.

    """
    valid = [_ALL, *Rule]
    names = text.split(",")
    for name in names:
        if name not in valid:
            message = f"unknown rule {name!r}, expected one of: {', '.join(valid)}"
            raise argparse.ArgumentTypeError(message)
    return names


def _parse_paths(text: str) -> list[Path]:
    """Split a comma-separated list of paths for argparse's type=."""
    return [Path(part) for part in text.split(",")]


def has_fixed(report: FileReport) -> bool:
    """Return True if any phase of report.result fixed at least one name, a method uses Self or a lazy import replaced a guarded one."""
    return report.self_methods > 0 or report.lazy_imports > 0 or any("fixed" in phase.values() for phase in report.result.values())


def has_unsafe(report: FileReport) -> bool:
    """Return True if any phase of report.result gave at least one name a reason to review."""
    return any(report.reasons.values()) if report.reasons else False


def is_clean(report: FileReport) -> bool:
    """Return True if the file has no error, report.result found no type parameter usage at all, and has_fixed is False."""
    return report.error is None and not has_fixed(report) and not any(report.result.values())


def _convert_methods_to_self(path: Path, min_python: tuple[int, int]) -> int:
    """Run SelfType on a file of a project that supports min_python and later, and return how many methods it converted."""
    recipe = SelfType(path)
    recipe.min_python = min_python
    recipe.run()
    return sum(outcome.changed for outcome in recipe.outcomes)


@dataclass(frozen=True)
class NameChanges:
    """The outcomes of a recipe, by name.

    Attributes:
        statuses: Maps each name to "fixed" if an outcome changed it, and to "unsafe" if outcomes only left it with a
            reason.
        reasons: The reasons of the outcomes that left the name unchanged; a fixed name has some too if it was also kept.
        kinds: Maps each name to its kind, such as "TypeVar".

    """

    statuses: dict[str, str]
    reasons: dict[str, set[UnsafeReason]]
    kinds: dict[str, str]


def _by_name(outcomes: Sequence[Outcome]) -> NameChanges:
    """Return the outcomes by name."""
    changed = {outcome.subject for outcome in outcomes if outcome.changed}
    reported = [outcome for outcome in outcomes if outcome.changed or outcome.reason is not None]
    reasons: dict[str, set[UnsafeReason]] = {}
    for outcome in outcomes:
        if isinstance(outcome.reason, UnsafeReason):
            reasons.setdefault(outcome.subject, set()).add(outcome.reason)
    return NameChanges(
        statuses={outcome.subject: "fixed" if outcome.subject in changed else "unsafe" for outcome in reported},
        reasons=reasons,
        kinds={outcome.subject: outcome.kind for outcome in outcomes if outcome.kind is not None},
    )


def _run(recipe: PythonRefactoring[PythonCstNode] | PythonRefactoring[PythonRstNode]) -> NameChanges:
    """Run recipe, and return its outcomes by name."""
    recipe.run()
    return _by_name(recipe.outcomes)


def process_file(
    path: Path,
    *,
    min_python: tuple[int, int],
    project_wide_imported_names: frozenset[str],
    selection: Selection = _DEFAULT_SELECTION,
    imported_declarations: ImportedDeclarations | None = None,
) -> FileReport:
    """Run the type parameter rules of selection on one file, in Rule order; return its FileReport.

    pep695 runs ConvertTypeParameters as the converted phase, orphans RemoveOrphanedTypeParameters as the orphaned
    phase, and private-names PrivateTypeParameterCheck as the renamed phase. self-type runs SelfType before converted,
    so a method gets Self and not a type parameter. With imported_declarations, converted also handles the type parameters
    the file imports from the other files of the project.
    The FileReport holds only the phases that finished. Any exception is caught, logged at debug level and stored on
    FileReport.error, so one bad file never aborts a batch run.
    """
    phases: dict[str, NameChanges] = {}
    self_methods = 0
    error: str | None = None
    try:
        if Rule.SELF_TYPE in selection.rules:
            self_methods = _convert_methods_to_self(path, min_python)
        # RemoveOrphanedTypeParameters takes the tree of ConvertTypeParameters, which a commit parses again.
        tree: PythonCstNode | None = None
        if Rule.PEP695 in selection.rules:
            convert = ConvertTypeParameters(path)
            convert.min_python = min_python
            convert.project_wide_imported_names = project_wide_imported_names
            if imported_declarations is not None:
                convert.imported_declarations = imported_declarations.of(path)
            phases["converted"] = _run(convert)
            tree = convert.root
        if Rule.ORPHANS in selection.rules:
            remove = RemoveOrphanedTypeParameters(path, tree)
            remove.project_wide_imported_names = project_wide_imported_names
            phases["orphaned"] = _run(remove)
        if Rule.PRIVATE_NAMES in selection.rules:
            phases["renamed"] = _run(PrivateTypeParameterCheck(path))
    except Exception as exc:
        _LOGGER.debug("%s failed", path, exc_info=True)
        error = f"{type(exc).__name__}: {exc}"
    return FileReport(
        path=path,
        result={phase: changes.statuses for phase, changes in phases.items()},
        error=error,
        reasons={phase: changes.reasons for phase, changes in phases.items()},
        kinds={name: kind for changes in phases.values() for name, kind in changes.kinds.items()},
        self_methods=self_methods,
    )


def _process_files(
    files: Sequence[Path], graph: ProjectImportGraph, project_root: Path, *, min_python: tuple[int, int], selection: Selection
) -> list[FileReport]:
    """Process files in order with selection, each with the names graph says the project imports from it.

    The declarations a file imports are resolved under project_root, without those of the files selection excludes.
    """
    imported_declarations = ImportedDeclarations(project_root, selection.excluded_files)
    reports: list[FileReport] = []
    for path in files:
        reports.append(
            process_file(
                path,
                min_python=min_python,
                project_wide_imported_names=graph.imported_names(path),
                selection=selection,
                imported_declarations=imported_declarations,
            )
        )
        cprint(f"File {path} checked.")
    return reports


def _clean_up_imports(paths: Sequence[Path], graph: ProjectImportGraph) -> None:
    """Remove the unused imports of each file in paths and sort its imports; a file that re-exports a name keeps them all."""
    re_exporting = [path for path in paths if graph.re_exports(path)]
    run_ruff_import_cleanup([path for path in paths if path not in re_exporting])
    run_ruff_import_cleanup(re_exporting, remove_unused=False)


def _remove_newly_orphaned(
    reports: Sequence[FileReport], graph: ProjectImportGraph, changed: Sequence[Path]
) -> tuple[list[FileReport], list[Path]]:
    """Run RemoveOrphanedTypeParameters again on each file of reports that other files import fewer names from.

    Reads the imports of the changed files into graph again first. Returns the reports, with a new orphaned phase for
    those files that keeps the declarations removed before, and the files it modified. An exception is caught, logged at
    debug level and stored on the file's report.
    """
    before = {report.path: graph.imported_names(report.path) for report in reports}
    for path in changed:
        graph.refresh(path)
    updated: list[FileReport] = []
    modified: list[Path] = []
    for report in reports:
        names = graph.imported_names(report.path)
        if "orphaned" not in report.result or not names < before[report.path]:
            updated.append(report)
            continue
        try:
            remove = RemoveOrphanedTypeParameters(report.path)
            remove.project_wide_imported_names = names
            changes = _run(remove)
        except Exception as exc:
            _LOGGER.debug("%s failed", report.path, exc_info=True)
            updated.append(replace(report, error=f"{type(exc).__name__}: {exc}"))
            continue
        if "fixed" in changes.statuses.values():
            modified.append(report.path)
        removed_before = {name: status for name, status in report.result["orphaned"].items() if status == "fixed"}
        updated.append(
            replace(
                report,
                result={**report.result, "orphaned": {**removed_before, **changes.statuses}},
                reasons={**(report.reasons or {}), "orphaned": changes.reasons},
                kinds={**(report.kinds or {}), **changes.kinds},
            )
        )
    return updated, modified


def _make_imports_lazy(report: FileReport, min_python: tuple[int, int]) -> FileReport:
    """Run TypeCheckingToLazy on the file of report; return report with the number of imports it moved out.

    A file that errored is not processed, and neither is any file when min_python is below PEP_810_MINIMUM. An exception
    is caught, logged at debug level and stored on the returned report's error, so one bad file never aborts a batch run.
    """
    if report.error is not None or min_python < PEP_810_MINIMUM:
        return report
    try:
        recipe = TypeCheckingToLazy(report.path)
        recipe.run()
    except Exception as exc:
        _LOGGER.debug("%s failed", report.path, exc_info=True)
        return replace(report, error=f"{type(exc).__name__}: {exc}")
    return replace(report, lazy_imports=sum(outcome.changed for outcome in recipe.outcomes))


def _files(count: int) -> str:
    """Return count with "file" pluralized, e.g. "1 file" or "2 files"."""
    return f"{count} file" if count == 1 else f"{count} files"


def _format_names(file_counts: Counter[str]) -> str:
    """Return the names, most files first then alphabetical, each with its file count if above one.

    Lists at most _MAX_LISTED_NAMES names and summarises the rest as "and N more".
    """
    ranked = sorted(file_counts.items(), key=lambda item: (-item[1], item[0]))
    listed = ", ".join(name if count == 1 else f"{name} ({_files(count)})" for name, count in ranked[:_MAX_LISTED_NAMES])
    hidden = len(ranked) - _MAX_LISTED_NAMES
    return f"{listed} and {hidden} more" if hidden > 0 else listed


def _format_manual_review_line(reports: Sequence[FileReport]) -> str | None:
    """Return the line with the number of files needing manual review and their reasons by frequency.

    Returns None when no file needs review.
    """
    needs_review = sum(1 for report in reports if has_unsafe(report))
    if not needs_review:
        return None
    reasons = ", ".join(f"{UNSAFE_RULES[reason].message} ({count})" for reason, count in rank_reasons(reports))
    return f"{_files(needs_review)} left for manual review: {reasons}."


def _format_commit_summary(reports: Sequence[FileReport], min_python: tuple[int, int], *, reformatted: int) -> str:
    """Build the copy-pasteable commit message: what was done to which names, why, and which tool did it.

    Names are grouped by action with the number of files they were fixed in, followed by the number of methods that use
    Self and of imports moved out of TYPE_CHECKING blocks. The subject names PEP 695 when a function was converted and
    both numbers are zero, and is "Modernise N files" otherwise. Each action that changed something gets a paragraph
    explaining it, and ruff format gets one when reformatted, the number of files it changed, is not zero. The message
    ends with a credit line.
    """
    modified = [report for report in reports if has_fixed(report)]
    names_by_action = {action: Counter[str]() for action in _FIXED_DESCRIPTIONS.values()}
    for report in modified:
        for name, actions in _fixed_descriptions(report).items():
            for action in actions:
                names_by_action[action][name] += 1
    version = ".".join(map(str, min_python))
    changes = [f"- {action}: {_format_names(file_counts)}" for action, file_counts in names_by_action.items() if file_counts]
    notes = [_FIXED_NOTES[phase] for phase, action in _FIXED_DESCRIPTIONS.items() if names_by_action[action]]
    self_methods = sum(report.self_methods for report in reports)
    if self_methods:
        changes.append(f"- methods that use Self: {self_methods}")
        notes.append(_SELF_NOTE)
    lazy_imports = sum(report.lazy_imports for report in reports)
    if lazy_imports:
        changes.append(f"- imports moved out of TYPE_CHECKING blocks: {lazy_imports}")
        notes.append(_LAZY_NOTE)
    if reformatted:
        notes.append(_RUFF_FORMAT_NOTE)
    converted = names_by_action[_FIXED_DESCRIPTIONS["converted"]]
    if converted and not self_methods and not lazy_imports:
        subject = f"Convert type parameters to PEP 695 syntax in {_files(len(modified))}"
    else:
        subject = f"Modernise {_files(len(modified))}"
    paragraphs = [f"{subject} (Python {version}+).", "\n".join(changes), *notes, _CREDIT_LINE]
    return "\n\n".join(paragraphs)


def _name_statuses(report: FileReport) -> dict[str, str]:
    """Return {name: "fixed" | "unsafe"} over all phases of report.result; "unsafe" wins if any phase gave the name a reason."""
    statuses: dict[str, str] = {}
    for phase in report.result.values():
        for name, status in phase.items():
            if statuses.get(name) != "unsafe":
                statuses[name] = status
    for phase_reasons in (report.reasons or {}).values():
        statuses.update(dict.fromkeys(phase_reasons, "unsafe"))
    return statuses


def count_by_kind(reports: Sequence[FileReport]) -> dict[str, KindCount]:
    """Count the type parameters the reports list, per kind (TypeVar, ParamSpec, TypeVarTuple).

    A name counts once per file, as needing review if any phase left it unsafe and as fixed otherwise.
    """
    counts = {kind: KindCount() for kind in _TYPE_PARAM_KINDS}
    for report in reports:
        kinds = report.kinds or {}
        for name, status in _name_statuses(report).items():
            count = counts[kinds[name]]
            count.reported += 1
            if status == "unsafe":
                count.needs_review += 1
            else:
                count.fixed += 1
    return counts


def rank_reasons(reports: Sequence[FileReport]) -> list[tuple[UnsafeReason, int]]:
    """Return each UnsafeReason the reports hit with its count, most common first, ties in UnsafeReason order.

    Every (phase, name) reason counts, so a name unsafe for two reasons counts under both.
    """
    phases = [phase for report in reports for phase in (report.reasons or {}).values()]
    counter = Counter(reason for phase in phases for reasons in phase.values() for reason in reasons)
    order = list(UnsafeReason)
    return sorted(counter.items(), key=lambda item: (-item[1], order.index(item[0])))


def _code(text: object) -> str:
    """Return text as a Markdown inline code span."""
    return f"`{text}`"


def _heading(text: str) -> str:
    """Return text as a bold Markdown line, used for the report's section headings."""
    return f"**{text}**"


def _table_row(cells: Sequence[str], widths: Sequence[int]) -> str:
    """Return one Markdown table row with each cell padded to its column width."""
    return "| " + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True)) + " |"


def _format_table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Return a Markdown table as lines, with every column padded to its widest cell and the dash row to the same width."""
    widths = [max(len(cell) for cell in column) for column in zip(headers, *rows, strict=True)]
    return [_table_row(headers, widths), _table_row(["-" * width for width in widths], widths), *(_table_row(row, widths) for row in rows)]


def _summary_tables(reports: Sequence[FileReport]) -> list[str]:
    """Return the report's summary tables: type parameters per kind, then the unsafe reasons by frequency.

    The reasons table is left out when no reason was hit.
    """
    headers = ["Kind", "Reported", "Fixed", "Needs review"]
    kind_rows = [[_code(kind), str(c.reported), str(c.fixed), str(c.needs_review)] for kind, c in count_by_kind(reports).items()]
    lines = ["", _heading("TYPE PARAMETERS BY KIND"), "", *_format_table(headers, kind_rows)]
    ranking = rank_reasons(reports)
    if ranking:
        reason_rows = [[UNSAFE_RULES[reason].message, str(count)] for reason, count in ranking]
        lines.extend(["", _heading("UNSAFE REASONS, MOST COMMON FIRST"), "", *_format_table(["Reason", "Count"], reason_rows)])
    return lines


def _join_with_blank_lines(entries: list[list[str]]) -> list[str]:
    """Flatten entries into one list of lines, with a blank line between consecutive entries."""
    lines: list[str] = []
    for index, entry in enumerate(entries):
        if index:
            lines.append("")
        lines.extend(entry)
    return lines


def _fixed_descriptions(report: FileReport) -> dict[str, list[str]]:
    """Return {name: [what was done to it]} for the names report.result fixed.

    A converted name isn't described as removed, because its declaration is always removed afterwards.
    """
    converted = {name for name, status in report.result.get("converted", {}).items() if status == "fixed"}
    descriptions: dict[str, list[str]] = {}
    for phase, names in report.result.items():
        for name, status in names.items():
            if status == "fixed" and not (phase == "orphaned" and name in converted):
                descriptions.setdefault(name, []).append(_FIXED_DESCRIPTIONS[phase])
    return descriptions


def _modified_entry(report: FileReport, project_root: Path) -> list[str]:
    """Return the MODIFIED lines for one file: its path relative to project_root, then what was done to its names, methods and imports."""
    lines = [f"  {_code(report.path.relative_to(project_root))}"]
    lines.extend(f"    {_code(name)}: {', '.join(texts)}" for name, texts in _fixed_descriptions(report).items())
    if report.self_methods:
        lines.append("    1 method uses Self" if report.self_methods == 1 else f"    {report.self_methods} methods use Self")
    if report.lazy_imports:
        imports = "1 import" if report.lazy_imports == 1 else f"{report.lazy_imports} imports"
        lines.append(f"    {imports} moved out of TYPE_CHECKING blocks")
    return lines


def _error_entry(report: FileReport, project_root: Path) -> list[str]:
    """Return the ERRORS lines for one file: its path relative to project_root and the first line of its error.

    The other lines of a multi-line error follow in a text code block, so their layout is kept.
    """
    first, *rest = (report.error or "").splitlines()
    lines = [f"  {_code(report.path.relative_to(project_root))}: {first}"]
    if rest:
        lines.extend(["", *(f"  {line}" if line else "" for line in ["```text", *rest, "```"])])
    return lines


@dataclass(frozen=True)
class _BindingLines:
    """The lines, counted from 1, where a file binds each name.

    Attributes:
        module_level: The line of each module-level TypeVar, ParamSpec or TypeVarTuple declaration, or else of the name
            in a module-level `from ... import` without `as`.
        type_parameters: The lines of the PEP 695 type parameters with each name.

    """

    module_level: dict[str, int]
    type_parameters: dict[str, list[int]]

    def of(self, name: str, phase: str) -> list[int]:
        """Return the lines of name's type parameters if phase is "renamed", else the line of its module-level binding."""
        if phase == "renamed":
            return self.type_parameters.get(name, [])
        line = self.module_level.get(name)
        return [] if line is None else [line]


def _binding_lines(path: Path) -> _BindingLines:
    """Parse the file at path and return the lines where it binds each name; none if a failed rule left a syntax error in it."""
    try:
        unit = PythonCstNode.load(path).translation_unit
    except cst.ParserSyntaxError:
        return _BindingLines({}, {})
    spans = unit.spans
    module_level: dict[str, int] = {}
    for statement in module_statements(unit.atu):
        if isinstance(statement, AnyImportFrom) and not isinstance(statement.names, cst.ImportStar):
            for alias in statement.names:
                if alias.asname is None:
                    module_level.setdefault(alias.evaluated_name, spans[alias].start.line)
    for name, declaration in find_type_param_declarations(unit.atu).items():
        module_level[name] = spans[declaration].start.line
    type_parameters: dict[str, list[int]] = {}
    for node, span in spans.items():
        if isinstance(node, cst.TypeParam):
            type_parameters.setdefault(node.param.name.value, []).append(span.start.line)
    return _BindingLines(module_level, type_parameters)


def _href(path: Path, report_dir: Path) -> str:
    """Return the URL of path relative to report_dir, which is on the same drive."""
    return quote(path.relative_to(report_dir, walk_up=True).as_posix())


def _name_link(name: str, lines: Sequence[int], href: str) -> str:
    """Return name linked to the first of lines in href, then links to the other lines; without lines, name as code."""
    if not lines:
        return _code(name)
    first, *others = lines
    other_links = f" ({', '.join(f'[L{line}]({href}#L{line})' for line in others)})" if others else ""
    return f"[{_code(name)}]({href}#L{first}){other_links}"


def _needs_review_groups(reports: Sequence[FileReport], project_root: Path, report_dir: Path) -> list[list[str]]:
    """Return one block of NEEDS MANUAL REVIEW lines per reason, most common reason first.

    A block is the reason as a heading, then each file it applies to with the names it applies to. The file links to
    its path from report_dir, and each name to the lines where the file binds it when the report is made.
    """
    names_by_reason: dict[UnsafeReason, dict[Path, dict[str, str]]] = {}
    for report in reports:
        for phase, phase_reasons in (report.reasons or {}).items():
            for name, reasons in phase_reasons.items():
                for reason in reasons:
                    names_by_reason.setdefault(reason, {}).setdefault(report.path, {}).setdefault(name, phase)
    binding_lines = {report.path: _binding_lines(report.path) for report in reports}
    groups: list[list[str]] = []
    for reason, _ in rank_reasons(reports):
        message = UNSAFE_RULES[reason].message
        group = [_heading(message[:1].upper() + message[1:])]
        for path, names in names_by_reason[reason].items():
            href = _href(path, report_dir)
            links = ", ".join(_name_link(name, binding_lines[path].of(name, phase), href) for name, phase in names.items())
            group.append(f"  [{_code(path.relative_to(project_root))}]({href}): {links}")
        groups.append(group)
    return groups


def _excluded_lines(excluded: Sequence[ExcludedPath], file_count: int) -> list[str]:
    """Return the EXCLUDED section: a heading with the number of paths and files, then each path as given, sorted.

    A directory is followed by the number of files it stands for.
    """
    path_count = f"{len(excluded)} path" if len(excluded) == 1 else f"{len(excluded)} paths"
    lines = ["", _heading(f"EXCLUDED ({path_count}, {_files(file_count)})")]
    for entry in sorted(excluded, key=lambda entry: entry.path):
        file_note = f" ({_files(len(entry.files))})" if entry.is_directory else ""
        lines.append(f"  {_code(entry.path)}{file_note}")
    return lines


def _format_report(
    reports: list[FileReport],
    *,
    project_root: Path,
    report_dir: Path,
    selection: Selection,
    commit_summary: str | None,
) -> str:
    """Build the full report, to be written in report_dir, as Markdown: MODIFIED / NEEDS MANUAL REVIEW / ERRORS sections.

    Files are listed by their path relative to project_root. MODIFIED lists each file with what was done to
    its names and imports, separated by a blank line; NEEDS MANUAL REVIEW groups the files and names by reason, as
    links to the files as they are now. Clean
    files (nothing to change or review) are only counted, not listed, so the report shows what needs
    attention. The COMMIT MESSAGE section, with commit_summary in a code block, follows the header lines and is only
    included when commit_summary is not None. The EXCLUDED section is only included when selection.excluded is not empty.
    """
    modified = [report for report in reports if has_fixed(report)]
    needs_review = [report for report in reports if has_unsafe(report)]
    errors = [report for report in reports if report.error is not None]
    clean_count = sum(1 for report in reports if is_clean(report))

    lines = [
        "Renaissance migration report",
        (
            f"Processed {len(reports)} files: {len(modified)} modified, {len(needs_review)} need "
            f"manual review, {clean_count} clean, {len(errors)} errors"
        ),
    ]
    if commit_summary is not None:
        lines.extend(["", _heading("COMMIT MESSAGE"), "", "```text", commit_summary, "```"])
    if selection.excluded:
        lines.extend(_excluded_lines(selection.excluded, len(selection.excluded_files)))
    lines.extend(_summary_tables(reports))
    lines.extend(["", _heading(f"MODIFIED ({len(modified)})")])
    lines.extend(_join_with_blank_lines([_modified_entry(report, project_root) for report in modified]))

    lines.extend(["", _heading(f"NEEDS MANUAL REVIEW ({len(needs_review)})")])
    if needs_review:
        lines.extend([f"  {DOCS_BASE_URL}", ""])
    lines.extend(_join_with_blank_lines(_needs_review_groups(needs_review, project_root, report_dir)))

    lines.extend(["", _heading(f"ERRORS ({len(errors)})")])
    lines.extend(_join_with_blank_lines([_error_entry(report, project_root) for report in errors]))
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the argument parser for this CLI's --help/usage text and flags."""
    parser = argparse.ArgumentParser(
        prog="migration_type_recipes.py",
        usage="%(prog)s [OPTIONS] --py MAJOR.MINOR path",
        epilog="\n".join(
            [
                "Rules, in the order they run:",
                *(f"    {rule:<15} {_RULE_DESCRIPTIONS[rule]}" for rule in Rule),
                "",
                "Examples:",
                "    python src/rejuvenation/migration_type_recipes.py ./repo --py 3.12 --report review.md --exclude folder/types.py,tests",
                "    python src/rejuvenation/migration_type_recipes.py ./repo --py 3.12 --select pep695,orphans",
            ],
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("path", type=Path, help="A .py file or a directory to scan.")
    parser.add_argument(
        "--py",
        type=_parse_py_version,
        required=True,
        metavar="MAJOR.MINOR",
        help="Minimum Python version the target project supports (3.12 or later).",
    )
    parser.add_argument("--report", type=Path, metavar="PATH", help="Write the full Markdown report to this file.")
    rule_selection = parser.add_argument_group("rule selection")
    rule_selection.add_argument(
        "--select",
        action="extend",
        type=_parse_rules,
        metavar="RULE",
        help=f"Comma-separated list of rules to run, or {_ALL} (the default).",
    )
    rule_selection.add_argument(
        "--ignore",
        action="extend",
        type=_parse_rules,
        default=[],
        metavar="RULE",
        help="Comma-separated list of rules not to run.",
    )
    file_selection = parser.add_argument_group("file selection")
    file_selection.add_argument(
        "--exclude",
        action="extend",
        type=_parse_paths,
        default=[],
        metavar="PATH",
        help=("Comma-separated list of files and directories, relative to the scanned directory, that are left untouched."),
    )
    return parser


def _selected_rules(parser: argparse.ArgumentParser, args: argparse.Namespace) -> frozenset[Rule]:
    """Return the rules of --select, every rule without it, minus the rules of --ignore.

    Calls parser.error, which exits with code 2, for a rule named in --select that cannot run as selected:
    lazy-imports with --py below PEP_810_MINIMUM.
    """
    named = set(args.select or [_ALL])
    ignored = set(args.ignore)
    selected = _ALL_RULES if _ALL in named else frozenset(map(Rule, named))
    rules = frozenset[Rule]() if _ALL in ignored else selected - frozenset(map(Rule, ignored))
    if Rule.LAZY_IMPORTS in named and Rule.LAZY_IMPORTS in rules and args.py < PEP_810_MINIMUM:
        minimum = ".".join(map(str, PEP_810_MINIMUM))
        parser.error(f"{Rule.LAZY_IMPORTS} requires --py {minimum} or higher")
    return rules


def _same_files(files: Iterable[Path], paths: Iterable[Path]) -> frozenset[Path]:
    """Return each of files that is one of paths on disk, also through a symbolic or hard link; a missing file is none."""

    def identity(path: Path) -> tuple[int, int]:
        """Return the device and the inode of the file that path leads to."""
        stat = path.stat()
        return stat.st_dev, stat.st_ino

    identities = {identity(path) for path in paths if path.exists()}
    return frozenset(file for file in files if file.exists() and identity(file) in identities)


def _selection(
    parser: argparse.ArgumentParser, args: argparse.Namespace, project_root: Path, project_files: Sequence[Path], rules: frozenset[Rule]
) -> Selection:
    """Build the Selection from rules and --exclude, whose paths are resolved against project_root.

    A directory stands for every Python file under it, and a file also for its links in project_files. Calls
    parser.error, which exits with code 2, if an --exclude path is neither a file nor a directory.
    """
    excluded: list[ExcludedPath] = []
    for given in args.exclude:
        full = project_root / given
        if full.is_file():
            files = frozenset({full.resolve()})
        elif full.is_dir():
            files = frozenset(path.resolve() for path in resolve_target_files(full))
        else:
            parser.error(f"--exclude: path does not exist: {given}")
        excluded.append(ExcludedPath(path=given, files=files | _same_files(project_files, files), is_directory=full.is_dir()))
    return Selection(rules=rules, excluded=tuple(excluded))


def _check_paths(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Call parser.error, which exits with code 2, if the path argument or the --report path cannot be used.

    The --report path must be in an existing directory on the drive of the path argument, and not be a directory or a
    Python file.
    """
    target: Path = args.path
    if not target.exists():
        parser.error(f"path does not exist: {target}")
    if target.is_file() and target.suffix != ".py":
        parser.error(f"not a Python file: {target}")
    report: Path | None = args.report
    if report is None:
        return
    if Path(report.resolve().anchor) != Path(target.resolve().anchor):
        parser.error(f"--report: not on the drive of {target}")
    if not report.parent.is_dir():
        parser.error(f"--report: directory does not exist: {report.parent}")
    if report.is_dir():
        parser.error(f"--report: is a directory: {report}")
    if report.suffix.lower() == ".py":
        parser.error(f"--report: is a Python file: {report}")


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments, run the selected rules across the target, print progress and the commit message, return an exit code.

    Each file that raised an exception is printed with its error after the progress lines. The manual review line is
    printed after the commit message, or alone without a modified file. The report is written only if --report is given.

    Exit codes: 0 on normal completion (files needing manual review are informational, not a
    failure), 2 on a usage error (bad path/argument), 3 if any file hit an unhandled exception.
    """
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    _check_paths(parser, args)
    rules = _selected_rules(parser, args)

    # Absolute and normalized, so file paths match the paths ProjectImportGraph resolves imports to.
    target: Path = args.path.resolve()
    files = resolve_target_files(target)
    if args.report is not None and _same_files(files, [args.report]):
        parser.error(f"--report: is a link to a Python file of the project: {args.report}")
    project_root = target if target.is_dir() else target.parent
    graph = ProjectImportGraph(files, project_root)

    selection = _selection(parser, args, project_root, files, rules)

    processed = [path for path in files if path not in selection.excluded_files]
    reports = _process_files(processed, graph, project_root, min_python=args.py, selection=selection)
    if Rule.LAZY_IMPORTS in rules:
        # Only once every type parameter phase is done, so those phases see the imports as the project wrote them.
        reports = [_make_imports_lazy(report, args.py) for report in reports]

    modified_paths = [report.path for report in reports if has_fixed(report)]
    if Rule.RUFF_IMPORTS in rules:
        _clean_up_imports(modified_paths, graph)
        if Rule.ORPHANS in rules:
            # Removing an import of a type parameter that a converted file no longer uses can leave its declaration unused,
            # and removing that declaration can do the same to one it used.
            # TODO(FrancescoPezzella): ruff keeps such an import when its target version is 3.14 or later, so the
            #  declaration stays: `from shapes import T` above `def first[T: int](x: T) -> T`.
            #  https://github.com/astral-sh/ruff/issues/30449
            changed_paths = modified_paths
            while changed_paths:
                reports, changed_paths = _remove_newly_orphaned(reports, graph, changed_paths)
                _clean_up_imports(changed_paths, graph)
                modified_paths = list(dict.fromkeys([*modified_paths, *changed_paths]))
    for report in reports:
        if report.error is not None:
            cprint(f"File {report.path} failed: {report.error}", "red")
    reformatted = run_ruff_format(modified_paths) if Rule.RUFF_FORMAT in rules else []

    commit_summary = _format_commit_summary(reports, args.py, reformatted=len(reformatted)) if modified_paths else None
    review_line = _format_manual_review_line(reports)
    if commit_summary is not None:
        cprint("")
        cprint(commit_summary, "green", attrs=["bold"])
    if review_line is not None:
        cprint("")
        cprint(review_line, "yellow", attrs=["bold"])

    if args.report is not None:
        report_text = _format_report(
            reports,
            project_root=project_root,
            report_dir=args.report.resolve().parent,
            selection=selection,
            commit_summary=commit_summary,
        )
        args.report.write_text(report_text)

    return 3 if any(report.error is not None for report in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
