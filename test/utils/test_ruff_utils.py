# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for RuffCleanup."""

from subprocess import CompletedProcess
lazy from pathlib import Path

import pytest
from hamcrest import assert_that, equal_to
lazy from pytest_mock import MockerFixture

from renaissance.utils.ruff_utils import RuffCleanup

CLEAN = "import os\n\nprint(os)\n"
UNUSED_IMPORT = "import os\nimport sys\n\nprint(os)\n"
UNUSED_IMPORT_WITH_AS = "import os\nimport sys as system\n\nprint(os)\n"
UNSORTED_IMPORTS = "import sys\nimport os\n\nprint(os, sys)\n"
SORTED_IMPORTS = "import os\nimport sys\n\nprint(os, sys)\n"
UNFORMATTED = "import os\n\nprint( os )\n"
LONG_SIGNATURE = "def f(first: int, second: int) -> int: ...\n"
WRAPPED_SIGNATURE = "def f(\n    first: int, second: int\n) -> int: ...\n"


def _clean_up(directory: Path, before: str, after: str, used_elsewhere: str = "") -> str:
    """Return what a file that changes from before to after looks like when its imports and its layout are cleaned up.

    Other files use only the name used_elsewhere from it.
    """
    file = directory / "module.py"
    file.write_text(before)
    cleanup = RuffCleanup(directory, [file], (3, 12))
    file.write_text(after)
    _fix_and_format(cleanup, file, used_elsewhere)
    return file.read_text()


def _fix_and_format(cleanup: RuffCleanup, file: Path, used_elsewhere: str = "") -> None:
    """Clean up the imports and the layout of file, from which other files use only the name used_elsewhere."""
    cleanup.fix_imports([file], lambda _, name: name == used_elsewhere)
    cleanup.format([file])


class TestRuffCleanup:
    """Tests for RuffCleanup."""

    @pytest.mark.parametrize(
        ("after", "expected"),
        [
            pytest.param(CLEAN, CLEAN, id="nothing-to-clean-up"),
            pytest.param(UNUSED_IMPORT, CLEAN, id="unused-import"),
            pytest.param(UNSORTED_IMPORTS, SORTED_IMPORTS, id="unsorted-imports"),
            pytest.param(UNFORMATTED, CLEAN, id="unformatted"),
            pytest.param(f"{UNUSED_IMPORT}\n\ndef f[T](x: T): ...\n", f"{CLEAN}\n\ndef f[T](x: T): ...\n", id="syntax-of-python-3.12"),
        ],
    )
    def test_cleans_up_a_file_that_was_clean(self, tmp_path: Path, after: str, expected: str) -> None:
        """What a change leaves behind in a clean file is fixed, whatever Python version the project names itself."""
        (tmp_path / "ruff.toml").write_text('target-version = "py310"\n')
        assert_that(_clean_up(tmp_path, CLEAN, after), equal_to(expected))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param(UNUSED_IMPORT, id="unused-import"),
            pytest.param(UNSORTED_IMPORTS, id="unsorted-imports"),
            pytest.param(UNFORMATTED, id="unformatted"),
            pytest.param("import os\nprint x\n", id="syntax-error"),
        ],
    )
    def test_leaves_what_was_there_before(self, tmp_path: Path, source: str) -> None:
        """A finding that the file already had is not fixed."""
        assert_that(_clean_up(tmp_path, source, source), equal_to(source))

    @pytest.mark.parametrize(
        ("source", "name"),
        [
            pytest.param(UNUSED_IMPORT, "sys", id="name"),
            pytest.param(UNUSED_IMPORT_WITH_AS, "system", id="name-with-as"),
        ],
    )
    def test_keeps_an_unused_import_that_another_file_uses(self, tmp_path: Path, source: str, name: str) -> None:
        """An import stays when another file imports its name from this one."""
        assert_that(_clean_up(tmp_path, CLEAN, source, used_elsewhere=name), equal_to(source))

    @pytest.mark.parametrize(
        ("settings", "expected"),
        [
            pytest.param("line-length = 40\n", WRAPPED_SIGNATURE, id="line-length"),
            pytest.param('exclude = ["module.py"]\n', LONG_SIGNATURE, id="excluded-file"),
        ],
    )
    def test_follows_the_settings_of_the_project(self, tmp_path: Path, settings: str, expected: str) -> None:
        """The ruff settings of the project decide how, and which files, are cleaned up."""
        (tmp_path / "ruff.toml").write_text(settings)
        assert_that(_clean_up(tmp_path, "", LONG_SIGNATURE), equal_to(expected))

    def test_ignores_the_settings_of_the_working_directory(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A project without ruff settings does not get those of the directory that the program runs in."""
        project, working_directory = tmp_path / "project", tmp_path / "elsewhere"
        project.mkdir()
        working_directory.mkdir()
        (working_directory / "ruff.toml").write_text("line-length = 40\n")
        monkeypatch.chdir(working_directory)
        assert_that(_clean_up(project, "", LONG_SIGNATURE), equal_to(LONG_SIGNATURE))

    def test_cleans_up_only_the_given_files(self, tmp_path: Path) -> None:
        """Without files, a file that is no longer clean stays as it is."""
        file = tmp_path / "module.py"
        file.write_text(CLEAN)
        cleanup = RuffCleanup(tmp_path, [file], (3, 12))
        file.write_text(UNUSED_IMPORT + UNFORMATTED)
        cleanup.fix_imports([], lambda _file, _name: False)
        cleanup.format([])
        assert_that(file.read_text(), equal_to(UNUSED_IMPORT + UNFORMATTED))

    @pytest.mark.parametrize(
        "settings",
        [
            pytest.param("fix = true\n", id="fix"),
            pytest.param("fix-only = true\n", id="fix-only"),
        ],
    )
    def test_checks_without_fixing(self, tmp_path: Path, settings: str) -> None:
        """Settings that make ruff fix what it finds change nothing before it is known what other files use."""
        (tmp_path / "ruff.toml").write_text(settings)
        assert_that(_clean_up(tmp_path, UNUSED_IMPORT, UNUSED_IMPORT), equal_to(UNUSED_IMPORT))
        assert_that(_clean_up(tmp_path, CLEAN, UNUSED_IMPORT, used_elsewhere="sys"), equal_to(UNUSED_IMPORT))

    def test_does_not_run_code_of_the_project(self, tmp_path: Path) -> None:
        """A file of the project that is named like ruff is not run in its place."""
        (tmp_path / "ruff.py").write_text("raise SystemExit(1)\n")
        assert_that(_clean_up(tmp_path, CLEAN, UNUSED_IMPORT), equal_to(CLEAN))

    def test_leaves_a_file_that_is_not_utf_8(self, tmp_path: Path) -> None:
        """A file with another encoding, which ruff cannot read, stays as it is."""
        file = tmp_path / "module.py"
        content = f'# coding: latin-1\n{UNUSED_IMPORT}x = "\xe9"\n'.encode("latin-1")
        file.write_bytes(content)
        cleanup = RuffCleanup(tmp_path, [file], (3, 12))
        _fix_and_format(cleanup, file)
        assert_that(file.read_bytes(), equal_to(content))

    @pytest.mark.parametrize(
        "after",
        [
            pytest.param(UNUSED_IMPORT, id="unused-import"),
            pytest.param(UNSORTED_IMPORTS, id="unsorted-imports"),
            pytest.param(UNFORMATTED, id="unformatted"),
        ],
    )
    def test_raises_when_ruff_cannot_write_a_file(self, tmp_path: Path, after: str) -> None:
        """A file that ruff should change but cannot write is an error."""
        file = tmp_path / "module.py"
        file.write_text(CLEAN)
        cleanup = RuffCleanup(tmp_path, [file], (3, 12))
        file.write_text(after)
        file.chmod(0o444)
        with pytest.raises(RuntimeError, match="Failed to"):
            _fix_and_format(cleanup, file)

    @pytest.mark.parametrize(
        "output",
        [
            pytest.param("", id="without-output"),
            pytest.param("[]", id="after-its-output"),
        ],
    )
    def test_raises_when_ruff_is_killed(self, tmp_path: Path, mocker: MockerFixture, output: str) -> None:
        """A ruff that is killed is an error, and does not count as one that finds nothing."""
        file = tmp_path / "module.py"
        file.write_text(CLEAN)
        mocker.patch("subprocess.run", return_value=CompletedProcess([], returncode=-25, stdout=output, stderr=""))
        with pytest.raises(RuntimeError, match="exit code -25"):
            RuffCleanup(tmp_path, [file], (3, 12))

    def test_raises_for_a_path_with_a_line_break(self, tmp_path: Path) -> None:
        """A path that ruff would read as two paths, of which one can be outside the project, is an error."""
        with pytest.raises(RuntimeError, match="line break"):
            RuffCleanup(tmp_path, [tmp_path / "a\n..", tmp_path / "module.py"], (3, 12))

    def test_raises_when_ruff_cannot_use_the_settings(self, tmp_path: Path) -> None:
        """Settings that ruff rejects are reported before anything changes."""
        (tmp_path / "ruff.toml").write_text('required-version = ">=99"\n')
        file = tmp_path / "module.py"
        file.write_text(CLEAN)
        with pytest.raises(RuntimeError, match="Required version"):
            RuffCleanup(tmp_path, [file], (3, 12))
