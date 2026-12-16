# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""CLI that modernizes type parameters (TypeVar, ParamSpec, TypeVarTuple) to PEP 695 and Self, and typing-only imports to PEP 810.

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
lazy from collections.abc import Sequence

from termcolor import cprint

from renaissance.project.project_scanner import PythonScanner
from renaissance.recipes.convert_type_parameters import MIN_SUPPORTED_PYTHON, ConvertTypeParameters
from renaissance.recipes.localize_type_parameters import LocalizeTypeParameters
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters
from renaissance.recipes.self_type import SelfType
from renaissance.recipes.type_checking_to_lazy import PEP_810_MINIMUM, TypeCheckingToLazy
from renaissance.recipes.type_parameter_rules import DOCS_BASE_URL, UNSAFE_RULES, UnsafeReason
from renaissance.utils.import_resolution import ProjectImportGraph
from renaissance.utils.ruff_utils import run_ruff_format, run_ruff_import_cleanup
lazy from renaissance.integrations.python.ast.cst_node import PythonCstNode
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode
lazy from renaissance.recipes.outcome import Outcome
lazy from renaissance.recipes.python_refactoring import PythonRefactoring

_LOGGER = logging.getLogger(__name__)
_MAJOR_MINOR_PART_COUNT = 2
_TYPE_PARAM_KINDS = ("TypeVar", "ParamSpec", "TypeVarTuple")
_FIXED_DESCRIPTIONS = {
    "converted": "converted to PEP 695 in functions",
    "orphaned": "unused declaration removed",
    "cross_file": "import replaced by a local declaration",
    "renamed": "leading underscore removed",
}
_MAX_LISTED_NAMES = 10
_ALL = "ALL"


class Rule(StrEnum):
    """A step of the migration, chosen by name with --select and --ignore; listed in the order the steps run."""

    LOCALIZE = "localize"
    SELF_TYPE = "self-type"
    PEP695 = "pep695"
    ORPHANS = "orphans"
    PRIVATE_NAMES = "private-names"
    LAZY_IMPORTS = "lazy-imports"
    RUFF_IMPORTS = "ruff-imports"
    RUFF_FORMAT = "ruff-format"


_ALL_RULES = frozenset(Rule)
_RULE_DESCRIPTIONS = {
    Rule.LOCALIZE: "copy the declarations of imported project type parameters into the importing file (needs pep695)",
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
    """Outcome of running the recipes against a single file."""

    path: Path
    result: dict[str, dict[str, str]] | None
    error: str | None
    reasons: dict[str, dict[str, UnsafeReason]] | None = None
    kinds: dict[str, str] | None = None
    ignored: frozenset[str] = frozenset()
    self_methods: int = 0
    lazy_imports: int = 0


@dataclass
class KindCount:
    """How many type parameters of one kind a run reported, and how many were fixed, need manual review or were ignored."""

    reported: int = 0
    fixed: int = 0
    needs_review: int = 0
    ignored: int = 0


@dataclass(frozen=True)
class ExcludedPath:
    """An --exclude path as given, and the absolute paths of the Python files it stands for."""

    path: Path
    files: frozenset[Path]
    is_directory: bool


@dataclass(frozen=True)
class Selection:
    """The rules to run, and the paths left untouched, whose type parameters are never copied into their importers."""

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
    """Return True if any phase of report.result fixed at least one name, a method uses Self or an import was made lazy."""
    if report.result is None:
        return False
    return report.self_methods > 0 or report.lazy_imports > 0 or any("fixed" in phase.values() for phase in report.result.values())


def has_unsafe(report: FileReport) -> bool:
    """Return True if any phase of report.result gave at least one name a reason to review."""
    return any(report.reasons.values()) if report.reasons else False


def is_clean(report: FileReport) -> bool:
    """Return True if report.result found no type parameter usage at all, and has_fixed is False."""
    if report.result is None:
        return False
    return not has_fixed(report) and not any(phase for phase in report.result.values())


def _convert_methods_to_self(path: Path) -> int:
    """Run SelfType on a file, and return how many methods it converted."""
    recipe = SelfType(path)
    recipe.run()
    return sum(outcome.changed for outcome in recipe.outcomes)


@dataclass(frozen=True)
class NameChanges:
    """The outcomes of a recipe, by name.

    Attributes:
        statuses: Maps each name to "fixed" if an outcome changed it, and to "unsafe" if outcomes only left it with a
            reason.
        reasons: The reason of an outcome that left the name unchanged; a fixed name has one too if it was also kept.
        kinds: Maps each name to its kind, such as "TypeVar".
        ignored: The names that outcomes left unchanged without a reason, as they asked.

    """

    statuses: dict[str, str]
    reasons: dict[str, UnsafeReason]
    kinds: dict[str, str]
    ignored: frozenset[str]


def _by_name(outcomes: Sequence[Outcome]) -> NameChanges:
    """Return the outcomes by name."""
    changed = {outcome.subject for outcome in outcomes if outcome.changed}
    reported = [outcome for outcome in outcomes if outcome.changed or outcome.reason is not None]
    return NameChanges(
        statuses={outcome.subject: "fixed" if outcome.subject in changed else "unsafe" for outcome in reported},
        reasons={outcome.subject: outcome.reason for outcome in outcomes if isinstance(outcome.reason, UnsafeReason)},
        kinds={outcome.subject: outcome.kind for outcome in outcomes if outcome.kind is not None},
        ignored=frozenset(outcome.subject for outcome in outcomes if outcome not in reported),
    )


def _run(recipe: PythonRefactoring[PythonCstNode] | PythonRefactoring[PythonRstNode]) -> NameChanges:
    """Run recipe, and return its outcomes by name."""
    recipe.run()
    return _by_name(recipe.outcomes)


def process_file(
    path: Path,
    *,
    min_python: tuple[int, int],
    project_root: Path,
    project_wide_imported_names: frozenset[str],
    selection: Selection = _DEFAULT_SELECTION,
) -> FileReport:
    """Run the type parameter rules of selection on one file, in Rule order; return its FileReport.

    pep695 runs LocalizeTypeParameters as the cross_file phase and ConvertTypeParameters as the converted phase, orphans
    RemoveOrphanedTypeParameters as the orphaned phase, and private-names PrivateTypeParameterCheck as the renamed
    phase. self-type runs SelfType between cross_file and converted, so a method gets Self and not a type parameter.
    The FileReport holds only the phases that ran. Any exception is caught, logged at debug level and stored on
    FileReport.error, so one bad file never aborts a batch run.
    """
    try:
        phases: dict[str, NameChanges] = {}
        # Each libcst recipe takes the tree of the one before, which a commit parses again.
        tree: PythonCstNode | None = None
        if Rule.PEP695 in selection.rules:
            localize = LocalizeTypeParameters(path)
            localize.project_root = project_root
            localize.ignore_localize_origins = selection.excluded_files
            localize.localize_imports = Rule.LOCALIZE in selection.rules
            phases["cross_file"] = _run(localize)
            tree = localize.typed_root
        self_methods = _convert_methods_to_self(path) if Rule.SELF_TYPE in selection.rules else 0
        if self_methods:
            tree = None
        if Rule.PEP695 in selection.rules:
            convert = ConvertTypeParameters(path, tree)
            convert.min_python = min_python
            phases["converted"] = _run(convert)
            tree = convert.typed_root
        if Rule.ORPHANS in selection.rules:
            remove = RemoveOrphanedTypeParameters(path, tree)
            remove.project_wide_imported_names = project_wide_imported_names
            phases["orphaned"] = _run(remove)
        if Rule.PRIVATE_NAMES in selection.rules:
            phases["renamed"] = _run(PrivateTypeParameterCheck(path))
    except Exception as exc:
        _LOGGER.debug("%s failed", path, exc_info=True)
        return FileReport(path=path, result=None, error=f"{type(exc).__name__}: {exc}")
    return FileReport(
        path=path,
        result={phase: changes.statuses for phase, changes in phases.items()},
        error=None,
        reasons={phase: changes.reasons for phase, changes in phases.items()},
        kinds={name: kind for changes in phases.values() for name, kind in changes.kinds.items()},
        ignored=frozenset(name for changes in phases.values() for name in changes.ignored),
        self_methods=self_methods,
    )


def _merge_reports(first: FileReport, second: FileReport) -> FileReport:
    """Return the report of a file processed twice: second's names replace first's, and first's other names stay.

    The methods that use Self are added up. A name that first fixed stays fixed. A reason from first is dropped when
    second evaluated the same name again. A second that errored is returned as it is.
    """
    if second.error is not None or first.result is None or second.result is None:
        return second
    first_reasons = first.reasons or {}
    second_reasons = second.reasons or {}
    return FileReport(
        path=first.path,
        result={
            phase: names | second.result.get(phase, {}) | {name: status for name, status in names.items() if status == "fixed"}
            for phase, names in first.result.items()
        },
        error=None,
        reasons={
            phase: {name: reason for name, reason in reasons.items() if name not in second.result.get(phase, {})}
            | second_reasons.get(phase, {})
            for phase, reasons in first_reasons.items()
        },
        kinds={**(first.kinds or {}), **(second.kinds or {})},
        ignored=first.ignored | second.ignored,
        self_methods=first.self_methods + second.self_methods,
    )


def _process_files(
    files: Sequence[Path],
    graph: ProjectImportGraph,
    *,
    min_python: tuple[int, int],
    project_root: Path,
    selection: Selection,
) -> dict[Path, FileReport]:
    """Process files in order with selection, each with the names graph says the project imports from it, again while those names change.

    graph re-reads each file's imports after it is processed. A file processed more than once gets one merged report.
    """
    reports: dict[Path, FileReport] = {}
    processed_with: dict[Path, frozenset[str]] = {}
    changed = True
    while changed:
        changed = False
        for path in files:
            imported_names = graph.imported_names(path)
            if processed_with.get(path) == imported_names:
                continue
            report = process_file(
                path,
                min_python=min_python,
                project_root=project_root,
                project_wide_imported_names=imported_names,
                selection=selection,
            )
            graph.refresh(path)
            if path in reports:
                reports[path] = _merge_reports(reports[path], report)
                cprint(f"File {path} checked again.")
            else:
                reports[path] = report
                cprint(f"File {path} checked.")
            processed_with[path] = imported_names
            changed = True
    return reports


def _make_imports_lazy(report: FileReport, min_python: tuple[int, int]) -> FileReport:
    """Run TypeCheckingToLazy on the file of report; return report with the number of imports made lazy.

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


def _format_commit_summary(reports: Sequence[FileReport], min_python: tuple[int, int]) -> str:
    """Build the copy-pasteable commit message: what was done to which names, and what is left for manual review.

    Names are grouped by action with the number of files they were fixed in, followed by the number of methods that use
    Self and of imports made lazy. The subject names PEP 695 when a function was converted and both numbers are zero,
    and is "Modernize N files" otherwise. The manual review line is left out when no file needs review.
    """
    modified = [report for report in reports if has_fixed(report)]
    names_by_action = {action: Counter[str]() for action in _FIXED_DESCRIPTIONS.values()}
    for report in modified:
        for name, actions in _fixed_descriptions(report).items():
            for action in actions:
                names_by_action[action][name] += 1
    version = ".".join(map(str, min_python))
    changes = [f"- {action}: {_format_names(file_counts)}" for action, file_counts in names_by_action.items() if file_counts]
    self_methods = sum(report.self_methods for report in reports)
    if self_methods:
        changes.append(f"- methods that use Self: {self_methods}")
    lazy_imports = sum(report.lazy_imports for report in reports)
    if lazy_imports:
        changes.append(f"- TYPE_CHECKING imports made lazy: {lazy_imports}")
    converted = names_by_action[_FIXED_DESCRIPTIONS["converted"]]
    if converted and not self_methods and not lazy_imports:
        subject = f"Convert type parameters to PEP 695 syntax in {_files(len(modified))}"
    else:
        subject = f"Modernize {_files(len(modified))}"
    lines = [f"{subject} (Python {version}+).", "", *changes]
    review_line = _format_manual_review_line(reports)
    if review_line is not None:
        lines.extend(["", review_line])
    return "\n".join(lines)


def _name_statuses(report: FileReport) -> dict[str, str]:
    """Return {name: "fixed" | "unsafe"} over all phases of report.result; "unsafe" wins if any phase gave the name a reason."""
    statuses: dict[str, str] = {}
    for phase in (report.result or {}).values():
        for name, status in phase.items():
            if statuses.get(name) != "unsafe":
                statuses[name] = status
    for phase_reasons in (report.reasons or {}).values():
        statuses.update(dict.fromkeys(phase_reasons, "unsafe"))
    return statuses


def count_by_kind(reports: Sequence[FileReport]) -> dict[str, KindCount]:
    """Count the type parameters the reports list, per kind (TypeVar, ParamSpec, TypeVarTuple).

    A name counts once per file, as needing review if any phase left it unsafe and as fixed otherwise. A name
    the file imports from an ignored file counts as ignored. Files that errored are skipped.
    """
    counts = {kind: KindCount() for kind in _TYPE_PARAM_KINDS}
    for report in reports:
        kinds = report.kinds or {}
        for name in report.ignored:
            counts[kinds[name]].reported += 1
            counts[kinds[name]].ignored += 1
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
    counter = Counter(reason for report in reports for phase in (report.reasons or {}).values() for reason in phase.values())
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


def _summary_tables(reports: Sequence[FileReport], *, show_ignored: bool) -> list[str]:
    """Return the report's summary tables: type parameters per kind, then the unsafe reasons by frequency.

    The Ignored column is only there when show_ignored is True. The reasons table is left out when no reason was hit.
    """
    headers = ["Kind", "Reported", "Fixed", "Needs review", *(["Ignored"] if show_ignored else [])]
    kind_rows = [
        [_code(kind), str(c.reported), str(c.fixed), str(c.needs_review), *([str(c.ignored)] if show_ignored else [])]
        for kind, c in count_by_kind(reports).items()
    ]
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

    A converted name isn't described as removed, because its declaration is always removed afterwards,
    and a removed name isn't described as localized.
    """
    result = report.result or {}
    converted = {name for name, status in result.get("converted", {}).items() if status == "fixed"}
    removed = {name for name, status in result.get("orphaned", {}).items() if status == "fixed"} - converted
    descriptions: dict[str, list[str]] = {}
    for phase, names in result.items():
        for name, status in names.items():
            if status == "fixed" and not (phase == "orphaned" and name in converted) and not (phase == "cross_file" and name in removed):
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
        lines.append(f"    {imports} made lazy")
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


def _needs_review_groups(reports: Sequence[FileReport], project_root: Path) -> list[list[str]]:
    """Return one block of NEEDS MANUAL REVIEW lines per reason, most common reason first.

    A block is the reason as a heading, then each file it applies to with the names it applies to.
    """
    names_by_reason: dict[UnsafeReason, dict[Path, list[str]]] = {}
    for report in reports:
        for phase_reasons in (report.reasons or {}).values():
            for name, reason in phase_reasons.items():
                names = names_by_reason.setdefault(reason, {}).setdefault(report.path, [])
                if name not in names:
                    names.append(name)
    groups: list[list[str]] = []
    for reason, _ in rank_reasons(reports):
        message = UNSAFE_RULES[reason].message
        files = names_by_reason[reason].items()
        groups.append(
            [
                _heading(message[:1].upper() + message[1:]),
                *(f"  {_code(path.relative_to(project_root))}: {', '.join(map(_code, names))}" for path, names in files),
            ],
        )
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
    selection: Selection,
    commit_summary: str | None,
) -> str:
    """Build the full report as Markdown: MODIFIED / NEEDS MANUAL REVIEW / ERRORS sections.

    Files are listed by their path relative to project_root. MODIFIED lists each file with what was done to
    its names and imports, separated by a blank line; NEEDS MANUAL REVIEW groups the files and names by reason. Clean
    files (nothing to change or review) are only counted, not listed, so the report shows what needs
    attention. The EXCLUDED section is only included when selection.excluded is not empty,
    and the Ignored column when it is not empty or the localize rule is not selected. The COMMIT MESSAGE section,
    with commit_summary in a code block, is only included when commit_summary is not None.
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
    if selection.excluded:
        lines.extend(_excluded_lines(selection.excluded, len(selection.excluded_files)))
    show_ignored = bool(selection.excluded) or Rule.LOCALIZE not in selection.rules
    lines.extend(_summary_tables(reports, show_ignored=show_ignored))
    lines.extend(["", _heading(f"MODIFIED ({len(modified)})")])
    lines.extend(_join_with_blank_lines([_modified_entry(report, project_root) for report in modified]))

    lines.extend(["", _heading(f"NEEDS MANUAL REVIEW ({len(needs_review)})")])
    if needs_review:
        lines.extend([f"  {DOCS_BASE_URL}", ""])
    lines.extend(_join_with_blank_lines(_needs_review_groups(needs_review, project_root)))

    lines.extend(["", _heading(f"ERRORS ({len(errors)})")])
    lines.extend(_join_with_blank_lines([_error_entry(report, project_root) for report in errors]))

    if commit_summary is not None:
        lines.extend(["", _heading("COMMIT MESSAGE"), "", "```text", commit_summary, "```"])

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
        help=(
            "Comma-separated list of files and directories, relative to the scanned directory, that are left untouched; "
            "their type parameters are not copied into the files importing them, which keep those imports."
        ),
    )
    return parser


def _selected_rules(parser: argparse.ArgumentParser, args: argparse.Namespace) -> frozenset[Rule]:
    """Return the rules of --select, every rule without it, minus the rules of --ignore.

    Calls parser.error, which exits with code 2, for a rule named in --select that cannot run as selected: localize
    without pep695, or lazy-imports with --py below PEP_810_MINIMUM.
    """
    named = set(args.select or [_ALL])
    ignored = set(args.ignore)
    selected = _ALL_RULES if _ALL in named else frozenset(map(Rule, named))
    rules = frozenset[Rule]() if _ALL in ignored else selected - frozenset(map(Rule, ignored))
    if Rule.LOCALIZE in named and Rule.LOCALIZE in rules and Rule.PEP695 not in rules:
        parser.error(f"{Rule.LOCALIZE} requires {Rule.PEP695}")
    if Rule.LAZY_IMPORTS in named and Rule.LAZY_IMPORTS in rules and args.py < PEP_810_MINIMUM:
        minimum = ".".join(map(str, PEP_810_MINIMUM))
        parser.error(f"{Rule.LAZY_IMPORTS} requires --py {minimum} or higher")
    return rules


def _selection(parser: argparse.ArgumentParser, args: argparse.Namespace, project_root: Path, rules: frozenset[Rule]) -> Selection:
    """Build the Selection from rules and --exclude, whose paths are resolved against project_root.

    A directory stands for every Python file under it. Calls parser.error, which exits with code 2, if an --exclude
    path is neither a file nor a directory.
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
        excluded.append(ExcludedPath(path=given, files=files, is_directory=full.is_dir()))
    return Selection(rules=rules, excluded=tuple(excluded))


def _check_paths(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Call parser.error, which exits with code 2, if the path argument or the --report directory cannot be used."""
    target: Path = args.path
    if not target.exists():
        parser.error(f"path does not exist: {target}")
    if target.is_file() and target.suffix != ".py":
        parser.error(f"not a Python file: {target}")
    if args.report is not None and not args.report.parent.is_dir():
        parser.error(f"--report: directory does not exist: {args.report.parent}")


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments, run the selected rules across the target, print progress and the commit message, return an exit code.

    Each file that raised an exception is printed with its error after the progress lines. Without a modified file,
    the manual review line is printed instead of the commit message. The report is written only if --report is given.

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
    project_root = target if target.is_dir() else target.parent
    graph = ProjectImportGraph(files, project_root)

    selection = _selection(parser, args, project_root, rules)

    processed = [path for group in graph.processing_order() for path in group if path not in selection.excluded_files]
    reports_by_path = _process_files(processed, graph, min_python=args.py, project_root=project_root, selection=selection)
    reports = [reports_by_path[path] for path in files if path in reports_by_path]
    if Rule.LAZY_IMPORTS in rules:
        # Only once every type parameter phase is done, so those phases see the imports as the project wrote them.
        reports = [_make_imports_lazy(report, args.py) for report in reports]
    for report in reports:
        if report.error is not None:
            cprint(f"File {report.path} failed: {report.error}", "red")

    modified_paths = [report.path for report in reports if has_fixed(report)]
    if Rule.RUFF_IMPORTS in rules:
        run_ruff_import_cleanup(modified_paths)
    if Rule.RUFF_FORMAT in rules:
        run_ruff_format(modified_paths)

    commit_summary = _format_commit_summary(reports, args.py) if modified_paths else None
    review_line = _format_manual_review_line(reports)
    if commit_summary is not None:
        cprint("")
        cprint(commit_summary, "green", attrs=["bold"])
    elif review_line is not None:
        cprint("")
        cprint(review_line, "yellow", attrs=["bold"])

    if args.report is not None:
        report_text = _format_report(
            reports,
            project_root=project_root,
            selection=selection,
            commit_summary=commit_summary,
        )
        args.report.write_text(report_text)

    return 3 if any(report.error is not None for report in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
