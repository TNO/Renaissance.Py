# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for PythonProject."""

from pathlib import Path

import pytest
from hamcrest import assert_that, equal_to
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.project.python_project import PythonProject

DECLARATION = 'from typing import TypeVar\n\nT = TypeVar("T")\n'
IMPORT = "from pkg.types import T\n"
MODULE_GETATTR = "def __getattr__(name):\n    return getattr(importlib.import_module(EXPORTS[name]), name)\n"
DYNAMIC_GETATTR = "for info in pkgutil.iter_modules(pkg.__path__, 'pkg.'):\n    getattr(importlib.import_module(info.name), 'T')\n"
GETATTR_OF_LABELS = "from pkg import types\nvalues = [getattr(types, name) for name in LABELS]\n"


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
            pytest.param("from pkg . types import T\n", id="spaces-in-the-module"),
            pytest.param("from pkg import types\nx = types.T\n", id="attribute-of-the-module"),
            pytest.param("import pkg.types\nx = pkg.types.T\n", id="attribute-of-a-dotted-module"),
            pytest.param("import pkg.types as m\nx = m.T\n", id="attribute-of-a-module-with-as"),
            pytest.param("from pkg import types\nx = (types.T)\n", id="attribute-in-parentheses"),
            pytest.param("from pkg import types\nx = getattr(types, 'T')\n", id="getattr"),
            pytest.param("from pkg import types\nx = getattr(types, 'T', None)\n", id="getattr-with-default"),
            pytest.param("from pkg import types\nname = 'T'\nx = getattr(types, name)\n", id="getattr-with-variable"),
            pytest.param("from pkg import types\nx = getattr(types, ('T'))\n", id="getattr-with-parentheses"),
            pytest.param("from pkg import types\ndef f(x: 'list[types.T]'): ...\n", id="attribute-in-a-string"),
            pytest.param(f"{DECLARATION}x = getattr(types, 'T')\n", id="getattr-next-to-its-own-declaration"),
            pytest.param("from pkg import types\nT = bytes(b'T')\nx = getattr(types, 'T')\n", id="getattr-next-to-bytes"),
            pytest.param(f"EXPORTS = {{'T': 'pkg.types'}}\n{MODULE_GETATTR}", id="export-map"),
            pytest.param(f"EXPORTS = {{'T': 'types'}}\n{MODULE_GETATTR}", id="export-map-with-module-name-only"),
            pytest.param(f"LABELS = {{'T': 'a type parameter'}}\n{GETATTR_OF_LABELS}", id="map-to-text"),
            pytest.param(f"LABELS = {{'T': 'parameter'}}\n{GETATTR_OF_LABELS}", id="map-to-a-word"),
            pytest.param(f"LABELS = {{'T': 'other'}}\n{GETATTR_OF_LABELS}", id="map-to-a-word-that-is-also-a-module"),
            pytest.param(f"LABELS = {{'T': 'typing.TypeVar'}}\n{GETATTR_OF_LABELS}", id="map-to-a-dotted-name-that-is-no-module"),
            pytest.param(DYNAMIC_GETATTR, id="getattr-of-a-module-without-its-name"),
            pytest.param(f"EXPORTS = {{'T': 'pkg.other_types'}}\n{DYNAMIC_GETATTR}", id="getattr-next-to-export-map-of-another-module"),
        ],
    )
    def test_finds_a_use_in_another_file(self, tmp_path: Path, source: str) -> None:
        """An import of the name counts as a use, and so does reading it as an attribute, also in a string or with getattr."""
        assert_that(_uses_elsewhere(tmp_path, {"pkg/types.py": DECLARATION, "pkg/other.py": source}, "pkg/types.py"))

    @pytest.mark.parametrize(
        ("file", "other_file", "source"),
        [
            pytest.param("src/pkg/types.py", "tests/test_types.py", IMPORT, id="src-layout"),
            pytest.param("pkg/types.py", "pkg/other.pyi", IMPORT, id="stub-file"),
            pytest.param("pkg/types.py", "pkg/__init__.py", "from .types import *\n", id="re-export"),
            pytest.param("pkg/__init__.py", "main.py", "from pkg import T\n", id="package"),
            pytest.param("pkg/__init__.py", "pkg/other.py", "from . import T\n", id="package-of-the-importing-file"),
            pytest.param("pkg/__init__.py", "pkg/sub/other.py", "from .. import T\n", id="parent-package-of-the-importing-file"),
            pytest.param("pkg/__init__.py", "main.py", "import pkg\nx = getattr(pkg, 'T')\n", id="getattr-of-a-package"),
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
            pytest.param(DECLARATION + "def f(x: T) -> T: ...\n\nx = getattr(f, 'name')\n", id="its-own-declaration-next-to-getattr"),
            pytest.param("x = 'T'\n", id="string-without-getattr"),
            pytest.param("from pkg.other_types import T\n", id="import-from-another-module"),
            pytest.param("from pkg.other_types import *\n", id="star-import-from-another-module"),
            pytest.param("from pkg.types import S\n\nT = 1\n", id="import-of-another-name"),
            pytest.param(f"EXPORTS = {{'T': 'pkg.other_types'}}\n{MODULE_GETATTR}", id="export-map-of-another-module"),
            pytest.param(f"EXPORTS = {{'T': '.other_types'}}\n{MODULE_GETATTR}", id="export-map-of-another-relative-module"),
            pytest.param(f"EXPORTS = {{'T': 'pkg.sub'}}\n{MODULE_GETATTR}", id="export-map-of-another-package"),
        ],
    )
    def test_finds_no_use_in_an_unrelated_file(self, tmp_path: Path, source: str) -> None:
        """A file that has the same name, but not from the given file, does not use it."""
        files = {"pkg/types.py": DECLARATION, "pkg/unrelated.py": source, "pkg/other_types.py": "", "pkg/sub/__init__.py": ""}
        assert_that(not _uses_elsewhere(tmp_path, files, "pkg/types.py"))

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

    @pytest.mark.parametrize(
        "name",
        [
            pytest.param("Δ", id="letter"),
            pytest.param("x\u0301", id="combining-mark"),
        ],
    )
    def test_finds_a_name_outside_ascii(self, tmp_path: Path, name: str) -> None:
        """A name with characters outside ASCII is found like any other name."""
        file = tmp_path / "types.py"
        file.write_text(f'{name} = TypeVar("{name}")\n')
        (tmp_path / "other.py").write_text(f"from types import {name}\n")
        assert_that(PythonProject(tmp_path).uses_elsewhere(file, name))

    def test_finds_a_use_in_a_file_that_is_newer_than_the_project(self, tmp_path: Path) -> None:
        """A file that did not exist when the project was made counts too."""
        file = tmp_path / "types.py"
        file.write_text(DECLARATION)
        project = PythonProject(tmp_path)
        (tmp_path / "other.py").write_text("from types import T\n")
        assert_that(project.uses_elsewhere(file, "T"))

    def test_finds_a_use_that_is_added_after_an_earlier_question(self, tmp_path: Path) -> None:
        """A file that changes between two questions is read again."""
        file = tmp_path / "types.py"
        file.write_text(DECLARATION)
        other = tmp_path / "other.py"
        other.write_text(DECLARATION)
        project = PythonProject(tmp_path)
        assert_that(not project.uses_elsewhere(file, "T"))
        other.write_text("from types import T\n")
        assert_that(project.uses_elsewhere(file, "T"))

    def test_parses_an_unchanged_file_once(self, tmp_path: Path, mocker: MockerFixture) -> None:
        """Questions about several names parse a file that does not change only once."""
        file = tmp_path / "types.py"
        file.write_text(DECLARATION)
        (tmp_path / "other.py").write_text("S = 1\nT = 1\n")
        load = mocker.spy(PythonCstNode, "load")
        project = PythonProject(tmp_path)
        assert_that([project.uses_elsewhere(file, name) for name in ("S", "T")], equal_to([False, False]))
        assert_that(load.call_count, equal_to(1))

    def test_does_not_count_the_file_itself(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A use in the given file is not a use elsewhere, also when the root is relative and the file is not."""
        file = tmp_path / "types.py"
        file.write_text(f"{DECLARATION}x = config.T\n")
        monkeypatch.chdir(tmp_path)
        assert_that(not PythonProject(Path()).uses_elsewhere(file, "T"))
