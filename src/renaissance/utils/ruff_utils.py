# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Ruff fixes and formatting for the files that a recipe changed."""

import json
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple
lazy from collections.abc import Callable, Iterable, Mapping, Sequence

UNUSED_IMPORT = "F401"
UNSORTED_IMPORTS = "I001"
UNFORMATTED = "unformatted"
# These options overrule a project that sets `fix` or `fix-only`.
WITHOUT_FIXES = ("--no-fix", "--no-fix-only")


class _Finding(NamedTuple):
    """Something that ruff reports about the code of file between start and end, which count lines and columns from 1."""

    code: str
    file: Path
    start: tuple[int, int]
    end: tuple[int, int]


class RuffCleanup:
    """Cleans up changed files with ruff, but only where ruff had nothing to report before the change.

    So a finding that a file already had stays, and the change to the file stays small. The ruff settings of the project
    apply, also those that exclude files, except for its Python version.
    """

    def __init__(self, root: Path, files: Sequence[Path], min_python: tuple[int, int]) -> None:
        """Record which of files, in the project under root that supports min_python and later, are clean now.

        Raises:
            RuntimeError: If ruff cannot run, for example because it rejects the settings of the project.

        """
        self._root = root
        self._check = ("check", "--target-version", f"py{min_python[0]}{min_python[1]}")
        imports = self._ruff([*self._check, *WITHOUT_FIXES, "--select", f"{UNUSED_IMPORT},{UNSORTED_IMPORTS}"], files)
        layout = self._ruff(["format", "--check"], files)
        # A file that ruff cannot read or parse has a finding with another code, and is not clean in any way.
        others = {finding.file for finding in [*imports, *layout] if finding.code not in {UNUSED_IMPORT, UNSORTED_IMPORTS, UNFORMATTED}}
        self._clean = {
            code: {file.resolve() for file in files} - others - {finding.file for finding in [*imports, *layout] if finding.code == code}
            for code in (UNUSED_IMPORT, UNSORTED_IMPORTS, UNFORMATTED)
        }

    def fix_imports(self, files: Iterable[Path], is_used_elsewhere: Callable[[Path, str], bool]) -> None:
        """Remove the unused imports of files and sort their imports.

        A file keeps all its unused imports if is_used_elsewhere tells that another file uses the name of one of them.

        Raises:
            RuntimeError: If ruff fails, for example because it cannot write a file.

        """
        paths = [file.resolve() for file in files]
        without_unused = self._clean_before(UNUSED_IMPORT, paths)
        unused = self._ruff([*self._check, *WITHOUT_FIXES, "--select", UNUSED_IMPORT], without_unused)
        needed = {finding.file for finding in unused if any(is_used_elsewhere(finding.file, name) for name in _names(finding))}
        self._ruff([*self._check, "--fix", "--select", UNUSED_IMPORT], [file for file in without_unused if file not in needed])
        self._ruff([*self._check, "--fix", "--select", UNSORTED_IMPORTS], self._clean_before(UNSORTED_IMPORTS, paths))

    def format(self, files: Iterable[Path]) -> None:
        """Format files.

        Raises:
            RuntimeError: If ruff fails, for example because it cannot write a file.

        """
        self._ruff(["format"], self._clean_before(UNFORMATTED, [file.resolve() for file in files]))

    def _clean_before(self, code: str, files: Sequence[Path]) -> list[Path]:
        """Return those of files that had no finding with code before the change."""
        return [file for file in files if file in self._clean[code]]

    def _ruff(self, arguments: Sequence[str], files: Sequence[Path]) -> list[_Finding]:
        """Run ruff with arguments on files, and return what it reports.

        Raises:
            RuntimeError: If ruff fails, or if the path of a file has a line break.

        """
        if not files:
            return []
        paths = [str(file.resolve()) for file in files]
        # In the file list, each line is a path.
        if any("\n" in path for path in paths):
            message = "ruff cannot run on a path with a line break"
            raise RuntimeError(message)
        with TemporaryDirectory() as directory:
            # The files can be too many for a command line.
            file_list = Path(directory) / "files.txt"
            file_list.write_text("\n".join(paths))
            options = ["--force-exclude", "--no-cache", "--output-format", "json", f"@{file_list}"]
            # With -P, Python does not take a `ruff.py` in the root of the project for ruff.
            result = subprocess.run(  # noqa: S603 (fixed arguments plus the caller's paths, no shell)
                [sys.executable, "-P", "-m", "ruff", *arguments, *options], capture_output=True, text=True, check=False, cwd=self._root
            )
        # Ruff also exits with 1 or 2 when it has findings, but then it prints them.
        has_findings = result.returncode in {1, 2} and result.stdout
        cannot_run = result.returncode != 0 and not has_findings
        # For a fixed file that it cannot write, `ruff check` only prints a warning.
        cannot_write = "--fix" in arguments and "Failed to lint" in result.stderr
        if cannot_run or cannot_write:
            message = f"ruff failed with exit code {result.returncode}: {result.stderr.strip()}"
            raise RuntimeError(message)
        return [
            _Finding(
                item["code"],
                Path(item["filename"]).resolve(),
                _position(item["location"]),
                _position(item["end_location"]),
            )
            for item in json.loads(result.stdout or "[]")
        ]


def _position(location: Mapping[str, int] | None) -> tuple[int, int]:
    """Return the line and column of location, or the start of the file for a finding without one."""
    return (location["row"], location["column"]) if location else (1, 1)


def _names(finding: _Finding) -> set[str]:
    """Return the names in the code of finding, such as `sys` and `system` for the unused import of `sys as system`."""
    lines = finding.file.read_text().split("\n")[finding.start[0] - 1 : finding.end[0]]
    lines[-1] = lines[-1][: finding.end[1] - 1]
    lines[0] = lines[0][finding.start[1] - 1 :]
    return set(re.findall(r"\w+", "\n".join(lines))) - {"as"}
