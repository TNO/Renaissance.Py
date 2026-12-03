# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""CLI that modernizes type parameters (TypeVar, ParamSpec, TypeVarTuple) to PEP 695 syntax and typing-only imports to PEP 810.

Runs TypeParameterCheck and then PrivateTypeParameterCheck on a file or directory, followed by TypeCheckingToLazy from
Python 3.15 on, and reports which files were modified and which need manual review.

Example:
    python src/rejuvenation/migration_type_recipes.py ./repo --py 3.12 --report review.md --ignore folder/types.py

"""

import argparse
import logging
import textwrap
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
lazy from collections.abc import Sequence

from termcolor import cprint

from renaissance.project.project_scanner import PythonScanner
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.step_runner import Step, run_steps
from renaissance.recipes.type_checking_to_lazy import PEP_810_MINIMUM, TypeCheckingToLazy
from renaissance.recipes.type_parameter_check import MIN_SUPPORTED_PYTHON, TypeParameterCheck
from renaissance.recipes.type_parameter_rules import DOCS_BASE_URL, UNSAFE_RULES, UnsafeReason
from renaissance.utils.import_resolution import ProjectImportGraph
from renaissance.utils.ruff_utils import run_ruff_format, run_ruff_import_cleanup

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


@dataclass
class FileReport:
    """Outcome of running the recipes against a single file."""

    path: Path
    result: dict[str, dict[str, str]] | None
    error: str | None
    reasons: dict[str, dict[str, UnsafeReason]] | None = None
    kinds: dict[str, str] | None = None
    ignored: frozenset[str] = frozenset()
    lazy_imports: int = 0


@dataclass
class KindCount:
    """How many type parameters of one kind a run reported, and how many were fixed, need manual review or were ignored."""

    reported: int = 0
    fixed: int = 0
    needs_review: int = 0
    ignored: int = 0


@dataclass(frozen=True)
class LocalizationSettings:
    """Whether imported type parameters are copied into the importing file, and the files they are never copied from."""

    enabled: bool = True
    ignored_files: frozenset[Path] = frozenset()


_DEFAULT_LOCALIZATION = LocalizationSettings()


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


def has_fixed(report: FileReport) -> bool:
    """Return True if any phase of report.result fixed at least one name, or an import was made lazy."""
    if report.result is None:
        return False
    return report.lazy_imports > 0 or any("fixed" in phase.values() for phase in report.result.values())


def has_unsafe(report: FileReport) -> bool:
    """Return True if any phase of report.result gave at least one name a reason to review."""
    return any(report.reasons.values()) if report.reasons else False


def is_clean(report: FileReport) -> bool:
    """Return True if report.result found no type parameter usage at all, and no import was made lazy."""
    if report.result is None:
        return False
    return report.lazy_imports == 0 and not any(phase for phase in report.result.values())


def process_file(
    path: Path,
    *,
    min_python: tuple[int, int],
    project_root: Path,
    project_wide_imported_names: frozenset[str],
    localization: LocalizationSettings = _DEFAULT_LOCALIZATION,
) -> FileReport:
    """Run TypeParameterCheck's three phases and then PrivateTypeParameterCheck on one file; return its FileReport.

    Any exception is caught, logged at debug level and stored on FileReport.error, so one bad file never aborts a batch run.
    """
    try:
        recipe = TypeParameterCheck(path)
        recipe.min_python = min_python
        recipe.project_root = project_root
        recipe.project_wide_imported_names = project_wide_imported_names
        recipe.ignore_localize_origins = localization.ignored_files
        recipe.localize_imports = localization.enabled
        result = recipe.check()
        private = PrivateTypeParameterCheck(path)
        result["renamed"] = run_steps([Step("renamed", private, private.check)])["renamed"]
        reasons = {
            "cross_file": recipe.cross_file_unsafe_reasons,
            "converted": recipe.converted_unsafe_reasons,
            "orphaned": recipe.orphaned_unsafe_reasons,
            "renamed": private.unsafe_reasons,
        }
    except Exception as exc:
        _LOGGER.debug("%s failed", path, exc_info=True)
        return FileReport(path=path, result=None, error=f"{type(exc).__name__}: {exc}")
    return FileReport(
        path=path,
        result=result,
        error=None,
        reasons=reasons,
        kinds={**recipe.type_param_kinds, **private.type_param_kinds},
        ignored=frozenset(recipe.ignored_names),
    )


def _merge_reports(first: FileReport, second: FileReport) -> FileReport:
    """Return the report of a file processed twice: second's names replace first's, and first's other names stay.

    A reason from first is dropped when second evaluated the same name again. A second that errored is returned as it is.
    """
    if second.error is not None or first.result is None or second.result is None:
        return second
    first_reasons = first.reasons or {}
    second_reasons = second.reasons or {}
    return FileReport(
        path=first.path,
        result={phase: {**names, **second.result.get(phase, {})} for phase, names in first.result.items()},
        error=None,
        reasons={
            phase: {name: reason for name, reason in reasons.items() if name not in second.result.get(phase, {})}
            | second_reasons.get(phase, {})
            for phase, reasons in first_reasons.items()
        },
        kinds={**(first.kinds or {}), **(second.kinds or {})},
        ignored=first.ignored | second.ignored,
    )


def _process_files(
    files: Sequence[Path],
    graph: ProjectImportGraph,
    *,
    min_python: tuple[int, int],
    project_root: Path,
    localization: LocalizationSettings,
) -> dict[Path, FileReport]:
    """Process files in order, each with the names graph says the project imports from it, again while those names change.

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
                localization=localization,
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
    return replace(report, lazy_imports=recipe.lazy_imports)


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

    Names are grouped by action with the number of files they were fixed in, followed by the number of imports made
    lazy. The manual review line is left out when no file needs review.
    """
    modified = [report for report in reports if has_fixed(report)]
    names_by_action = {action: Counter[str]() for action in _FIXED_DESCRIPTIONS.values()}
    for report in modified:
        for name, actions in _fixed_descriptions(report).items():
            for action in actions:
                names_by_action[action][name] += 1
    version = ".".join(map(str, min_python))
    changes = [f"- {action}: {_format_names(file_counts)}" for action, file_counts in names_by_action.items() if file_counts]
    subject = f"Convert type parameters to PEP 695 syntax in {_files(len(modified))}"
    lazy_imports = sum(report.lazy_imports for report in reports)
    if lazy_imports:
        changes.append(f"- TYPE_CHECKING imports made lazy: {lazy_imports}")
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
    """Return the MODIFIED lines for one file: its path relative to project_root, what was done to each name, the lazy imports."""
    lines = [f"  {_code(report.path.relative_to(project_root))}"]
    lines.extend(f"    {_code(name)}: {', '.join(texts)}" for name, texts in _fixed_descriptions(report).items())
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


def _format_report(
    reports: list[FileReport],
    *,
    project_root: Path,
    localization: LocalizationSettings,
    commit_summary: str | None,
) -> str:
    """Build the full report as Markdown: MODIFIED / NEEDS MANUAL REVIEW / ERRORS sections.

    Files are listed by their path relative to project_root. MODIFIED lists each file with what was done to
    its names and imports, separated by a blank line; NEEDS MANUAL REVIEW groups the files and names by reason. Clean
    files (nothing to change or review) are only counted, not listed, so the report shows what needs
    attention. The IGNORED FILES section is only included when localization.ignored_files is not empty,
    and the Ignored column when it is not empty or localization is disabled. The COMMIT MESSAGE section,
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
    if localization.ignored_files:
        lines.extend(["", _heading(f"IGNORED FILES ({len(localization.ignored_files)})")])
        lines.extend(f"  {_code(ignored.relative_to(project_root))}" for ignored in sorted(localization.ignored_files))
    lines.extend(_summary_tables(reports, show_ignored=bool(localization.ignored_files) or not localization.enabled))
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
        description=(
            "Modernize legacy TypeVar/ParamSpec/TypeVarTuple usage to PEP 695 syntax, "
            "drop the leading underscore of its type parameters, "
            "and from Python 3.15 on make the imports of TYPE_CHECKING blocks lazy."
        ),
        epilog=textwrap.dedent("""\
            Examples:
                python src/rejuvenation/migration_type_recipes.py ./repo --py 3.12 --report review.md --ignore folder/types.py
            """),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("path", type=Path, help="A .py file or a directory to scan.")
    parser.add_argument(
        "--py",
        type=_parse_py_version,
        required=True,
        metavar="MAJOR.MINOR",
        help=("Minimum Python version the target project supports is 3.12."),
    )
    parser.add_argument("--report", type=Path, metavar="PATH", help="Write the full Markdown report to this file.")
    parser.add_argument(
        "--no-ruff",
        action="store_true",
        help=(
            "Skip the final `ruff check --fix --select F401,I001` and `ruff format` pass that drops imports made"
            " unused, sorts the rest and formats the files."
        ),
    )
    parser.add_argument(
        "--ignore",
        action="extend",
        nargs="+",
        type=Path,
        default=[],
        metavar="FILE",
        help=(
            "Files, relative to the scanned directory, that are left untouched; their type parameters are not copied "
            "into the files importing them, which keep those imports. Give the path argument first, since this option "
            "takes every value after it."
        ),
    )
    parser.add_argument(
        "--no-localization",
        action="store_true",
        help=(
            "Keep the imports of project type parameters instead of copying their declarations into the importing file; "
            "the functions using them are not converted."
        ),
    )
    return parser


def _localization_settings(parser: argparse.ArgumentParser, args: argparse.Namespace, project_root: Path) -> LocalizationSettings:
    """Build the LocalizationSettings from --no-localization and --ignore, the latter resolved against project_root.

    Calls parser.error, which exits with code 2, if an --ignore file does not exist.
    """
    for ignored in args.ignore:
        if not (project_root / ignored).is_file():
            parser.error(f"--ignore: file does not exist: {ignored}")
    return LocalizationSettings(
        enabled=not args.no_localization,
        ignored_files=frozenset((project_root / ignored).resolve() for ignored in args.ignore),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Parse arguments, run the recipes across the target, print progress and the commit message, return an exit code.

    Each file that raised an exception is printed with its error after the progress lines. Without a modified file,
    the manual review line is printed instead of the commit message. The report is written only if --report is given.

    Exit codes: 0 on normal completion (files needing manual review are informational, not a
    failure), 2 on a usage error (bad path/argument), 3 if any file hit an unhandled exception.
    """
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    target: Path = args.path
    if not target.exists():
        parser.error(f"path does not exist: {target}")
    if target.is_file() and target.suffix != ".py":
        parser.error(f"not a Python file: {target}")
    if args.report is not None and not args.report.parent.is_dir():
        parser.error(f"--report: directory does not exist: {args.report.parent}")

    # Absolute and normalized, so file paths match the paths ProjectImportGraph resolves imports to.
    target = target.resolve()
    files = resolve_target_files(target)
    project_root = target if target.is_dir() else target.parent
    graph = ProjectImportGraph(files, project_root)

    localization = _localization_settings(parser, args, project_root)

    processed = [path for group in graph.processing_order() for path in group if path not in localization.ignored_files]
    reports_by_path = _process_files(processed, graph, min_python=args.py, project_root=project_root, localization=localization)
    # Only once every type parameter phase is done, so those phases see the imports as the project wrote them.
    reports = [_make_imports_lazy(reports_by_path[path], args.py) for path in files if path in reports_by_path]
    for report in reports:
        if report.error is not None:
            cprint(f"File {report.path} failed: {report.error}", "red")

    modified_paths = [report.path for report in reports if has_fixed(report)]
    ruff_ran = bool(modified_paths) and not args.no_ruff
    if ruff_ran:
        run_ruff_import_cleanup(modified_paths)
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
            localization=localization,
            commit_summary=commit_summary,
        )
        args.report.write_text(report_text)

    return 3 if any(report.error is not None for report in reports) else 0


if __name__ == "__main__":
    raise SystemExit(main())
