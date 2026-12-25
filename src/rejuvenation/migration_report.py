# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The report and the commit message of a migration."""

from collections import Counter
from typing import NamedTuple
lazy from collections.abc import Mapping, Sequence
lazy from pathlib import Path

lazy from renaissance.recipes.outcome import Outcome

CREDIT = "Made with https://github.com/TNO/Renaissance.Py"


class RuleResult(NamedTuple):
    """What a rule of a migration did.

    Attributes:
        rule: The name of the rule.
        summary: What it does, with `{}` for a number and `|` after the noun it counts, such as `Make {} import| lazy`.
        outcomes: What its recipe decided in each file.

    """

    rule: str
    summary: str
    outcomes: Mapping[Path, Sequence[Outcome]]

    @property
    def changed(self) -> dict[Path, list[str]]:
        """Return the subjects that the rule changed in each file, without the files where it changed nothing."""
        subjects = {file: [outcome.subject for outcome in outcomes if outcome.changed] for file, outcomes in self.outcomes.items()}
        return {file: names for file, names in subjects.items() if names}

    @property
    def left(self) -> dict[str, dict[Path, list[str]]]:
        """Return the subjects that the rule left unchanged in each file, by reason."""
        subjects: dict[str, dict[Path, list[str]]] = {}
        for file, outcomes in self.outcomes.items():
            for outcome in outcomes:
                if outcome.reason is not None:
                    subjects.setdefault(outcome.reason, {}).setdefault(file, []).append(outcome.subject)
        return subjects


class MigrationReport(NamedTuple):
    """What a migration did.

    Attributes:
        root: The directory of the project.
        min_python: The oldest Python version that the project supports.
        checked: The number of files that were checked.
        changed: The files that changed.
        errors: The error of each file on which a recipe failed.
        results: What the recipe of each rule did.
        ruff_error: The error of ruff if it failed after the recipes ran.

    """

    root: Path
    min_python: tuple[int, int]
    checked: int
    changed: Sequence[Path]
    errors: Mapping[Path, Exception]
    results: Sequence[RuleResult]
    ruff_error: Exception | None = None

    @property
    def left_count(self) -> int:
        """Return how many subjects were left unchanged for a reason."""
        return sum(len(names) for result in self.results for files in result.left.values() for names in files.values())

    @property
    def commit_message(self) -> str:
        """Return a commit message for the changes, or no text without changes."""
        counts = [(result.summary, sum(map(len, result.changed.values()))) for result in self.results]
        changes = [f"- {_counted(summary, count)}.\n" for summary, count in counts if count]
        if not changes:
            return ""
        version = ".".join(map(str, self.min_python))
        return f"Modernise the type hints for Python {version} and later.\n\n{''.join(changes)}\n{CREDIT}\n"

    def to_markdown(self) -> str:
        """Return the report as Markdown, without the sections that would be empty."""
        blocks = [
            "# Renaissance migration report",
            f"Files checked: {self.checked}, changed: {len(self.changed)}, failed: {len(self.errors)}.",
        ]
        if self.commit_message:
            blocks += ["## Commit message", f"```text\n{self.commit_message}```"]
        changed = [(result.rule, self._file_lines(result.changed)) for result in self.results if result.changed]
        left = [(result.rule, self._reason_lines(result.left)) for result in self.results if result.left]
        for title, rules in (("## Changed", changed), ("## Left unchanged", left)):
            if rules:
                blocks.append(title)
            for rule, lines in rules:
                blocks += [f"### `{rule}`", "\n".join(lines)]
        failures = [f"- {self._path(file)}: {error_summary(error)}" for file, error in self.errors.items()]
        if self.ruff_error:
            failures.append(f"- {error_summary(self.ruff_error)}")
        if failures:
            blocks += ["## Failed", "\n".join(failures)]
        return "\n\n".join(blocks) + "\n"

    def _path(self, file: Path) -> str:
        """Return the path of file in the project, as code."""
        return f"`{file.relative_to(self.root).as_posix()}`"

    def _file_lines(self, subjects: Mapping[Path, Sequence[str]]) -> list[str]:
        """Return a list item for each file with its subjects; one that occurs more often has its number."""
        lines: list[str] = []
        for file, names in subjects.items():
            # An import can be on several lines.
            counts = Counter(" ".join(name.split()) for name in names)
            listed = ", ".join(f"`{name}`" if count == 1 else f"`{name}` ({count})" for name, count in counts.items())
            lines.append(f"- {self._path(file)}: {listed}")
        return lines

    def _reason_lines(self, subjects: Mapping[str, Mapping[Path, Sequence[str]]]) -> list[str]:
        """Return a list item for each reason in words, followed by the indented items of its files."""
        lines: list[str] = []
        for reason, files in subjects.items():
            lines += [f"- {reason.replace('_', ' ')}", *(f"  {line}" for line in self._file_lines(files))]
        return lines


def error_summary(error: Exception) -> str:
    """Return the type of error and the first line of its message."""
    return f"{type(error).__name__}: {str(error).partition('\n')[0]}"


def _counted(summary: str, count: int) -> str:
    """Return summary, which has the form of RuleResult.summary, with count filled in."""
    before, _, after = summary.partition("|")
    return f"{before.format(count)}{'' if count == 1 else 's'}{after}"
