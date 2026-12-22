# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for PythonProject."""

from pathlib import Path

import pytest
from hamcrest import assert_that

from renaissance.project.python_project import PythonProject

DECLARATION = 'from typing import TypeVar\n\nT = TypeVar("T")\n'
IMPORT = "from pkg.types import T\n"


def _uses_elsewhere(root: Path, files: dict[str, str], file: str) -> bool:
    """Write files, a map from path to source, under root; return whether another file than file uses its name T.

    The files are written in Latin-1, so a character outside ASCII makes a file that is not valid UTF-8.
    """
    for path, source in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(source, encoding="latin-1")
    return PythonProject(root).uses_elsewhere(root / file, "T")


class TestUsesElsewhere:
    """Tests for PythonProject.uses_elsewhere."""

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param(IMPORT, id="absolute-import"),
            pytest.param("from .types import T\n", id="relative-import"),
            pytest.param("from pkg.types import S, T\n", id="one-of-several-names"),
            pytest.param("from pkg.types import T as Item\n", id="import-with-as"),
            pytest.param("lazy from pkg.types import T\n", id="lazy-import"),
            pytest.param("def f():\n    from pkg.types import T\n", id="import-in-a-function"),
            pytest.param("from pkg.types import *\n", id="star-import"),
            pytest.param("from pkg import types\nx = types.T\n", id="attribute-of-the-module"),
            pytest.param("import pkg.types\nx = pkg.types.T\n", id="attribute-of-a-dotted-module"),
            pytest.param("import pkg.types as m\nx = m.T\n", id="attribute-of-a-module-with-as"),
        ],
    )
    def test_finds_a_use_in_another_file(self, tmp_path: Path, source: str) -> None:
        """An import of the name counts as a use, and so does reading it as an attribute."""
        assert_that(_uses_elsewhere(tmp_path, {"pkg/types.py": DECLARATION, "pkg/other.py": source}, "pkg/types.py"))

    @pytest.mark.parametrize(
        ("file", "other_file", "source"),
        [
            pytest.param("src/pkg/types.py", "tests/test_types.py", IMPORT, id="src-layout"),
            pytest.param("pkg/types.py", "pkg/__init__.py", "from .types import *\n", id="re-export"),
            pytest.param("pkg/__init__.py", "main.py", "from pkg import T\n", id="package"),
            pytest.param("pkg/__init__.py", "pkg/other.py", "from . import T\n", id="package-of-the-importing-file"),
            pytest.param("pkg/__init__.py", "pkg/sub/other.py", "from .. import T\n", id="parent-package-of-the-importing-file"),
        ],
    )
    def test_finds_a_use_wherever_the_files_are(self, tmp_path: Path, file: str, other_file: str, source: str) -> None:
        """The use is found in each layout of the project, also when the name belongs to a package."""
        assert_that(_uses_elsewhere(tmp_path, {file: DECLARATION, other_file: source}, file))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("x = 1\n", id="name-not-in-the-file"),
            pytest.param("print x\n", id="name-not-in-an-unreadable-file"),
            pytest.param(DECLARATION + "def f(x: T) -> T: ...\n", id="its-own-declaration"),
            pytest.param("from pkg.other_types import T\n", id="import-from-another-module"),
            pytest.param("from pkg.other_types import *\n", id="star-import-from-another-module"),
            pytest.param("from pkg.types import S\n\nT = 1\n", id="import-of-another-name"),
        ],
    )
    def test_finds_no_use_in_an_unrelated_file(self, tmp_path: Path, source: str) -> None:
        """A file that has the same name, but not from the given file, does not use it."""
        assert_that(not _uses_elsewhere(tmp_path, {"pkg/types.py": DECLARATION, "pkg/unrelated.py": source}, "pkg/types.py"))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param(f"{IMPORT}print T\n", id="syntax-error"),
            pytest.param(f'{IMPORT}x = "\xe9"\n', id="not-utf-8"),
            pytest.param(f'{IMPORT}x = t"a" t"b"\n', id="t-strings-that-libcst-cannot-parse"),
        ],
    )
    def test_takes_the_name_in_an_unreadable_file_for_a_use(self, tmp_path: Path, source: str) -> None:
        """A file that cannot be parsed counts as a use when its text has the name."""
        assert_that(_uses_elsewhere(tmp_path, {"pkg/types.py": DECLARATION, "pkg/broken.py": source}, "pkg/types.py"))

    def test_does_not_count_the_file_itself(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A use in the given file is not a use elsewhere, also when the root is relative and the file is not."""
        file = tmp_path / "types.py"
        file.write_text(f"{DECLARATION}x = config.T\n")
        monkeypatch.chdir(tmp_path)
        assert_that(not PythonProject(Path()).uses_elsewhere(file, "T"))
