# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Ruff fixes and formatting for the files a recipe changed."""

import subprocess
import sys
lazy from collections.abc import Sequence
lazy from pathlib import Path


def run_ruff_import_cleanup(paths: Sequence[Path], *, remove_unused: bool = True) -> None:
    """Remove unused imports, unless remove_unused is False, and sort the imports of each file in place.

    Runs `ruff check --fix --select F401,I001`, without F401 when remove_unused is False, with the ruff settings that
    apply to each path. Does nothing when paths is empty.
    """
    if not paths:
        return
    rules = "F401,I001" if remove_unused else "I001"
    subprocess.run(  # noqa: S603 (fixed arguments plus the caller's paths, no shell)
        [sys.executable, "-m", "ruff", "check", "--fix", "--select", rules, *(str(path) for path in paths)],
        capture_output=True,
        check=False,
    )


def run_ruff_format(paths: Sequence[Path]) -> list[Path]:
    """Format each whole file in place, and return the paths whose content changed.

    Runs `ruff format` with the ruff settings that apply to each path. Does nothing when paths is empty.
    """
    if not paths:
        return []
    before = {path: path.read_bytes() for path in paths}
    subprocess.run(  # noqa: S603 (fixed arguments plus the caller's paths, no shell)
        [sys.executable, "-m", "ruff", "format", *(str(path) for path in paths)],
        capture_output=True,
        check=False,
    )
    return [path for path in paths if path.read_bytes() != before[path]]
