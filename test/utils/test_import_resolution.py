# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for renaissance.utils.import_resolution."""

from pathlib import Path

import pytest
from hamcrest import assert_that, equal_to, has_item, has_key, not_

from renaissance.utils.import_resolution import (
    ProjectImportGraph,
    imported_project_names,
    resolve_project_module,
)


@pytest.fixture
def project_tree(tmp_path: Path) -> Path:
    """Build a small redis-py-shaped tree: redis/typing.py, redis/commands/{__init__,sibling,core}.py."""
    (tmp_path / "redis" / "commands").mkdir(parents=True)
    (tmp_path / "redis" / "typing.py").write_text("AnyKeyT = 1\n")
    (tmp_path / "redis" / "commands" / "__init__.py").write_text("Y = 1\n")
    (tmp_path / "redis" / "commands" / "sibling.py").write_text("Z = 1\n")
    (tmp_path / "redis" / "commands" / "core.py").write_text("from ..typing import AnyKeyT\n")
    return tmp_path


class TestResolveProjectModule:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("importing_file_rel", "module", "level", "expected_rel"),
        [
            ("redis/commands/core.py", "redis.typing", 0, "redis/typing.py"),
            ("redis/commands/core.py", "redis.commands", 0, "redis/commands/__init__.py"),
            ("redis/commands/core.py", "sibling", 1, "redis/commands/sibling.py"),
            ("redis/commands/core.py", "typing", 2, "redis/typing.py"),
            ("redis/commands/core.py", None, 1, "redis/commands/__init__.py"),
            ("redis/commands/core.py", "typing", 0, None),
            ("redis/commands/core.py", "nonexistent.module", 0, None),
        ],
    )
    def test_resolve(
        self,
        project_tree: Path,
        importing_file_rel: str,
        module: str | None,
        level: int,
        expected_rel: str | None,
    ) -> None:
        """Absolute, relative and package imports resolve to their project file, or None outside the project."""
        importing_file = project_tree / importing_file_rel
        expected = project_tree / expected_rel if expected_rel is not None else None
        assert_that(resolve_project_module(importing_file, project_tree, module, level), equal_to(expected))

    @pytest.mark.parametrize(
        ("package_file", "expected"),
        [
            pytest.param("__init__.py", "shapes/__init__.py", id="package"),
            pytest.param("other.py", "shapes.py", id="directory-without-init"),
        ],
    )
    def test_module_next_to_a_directory_of_the_same_name(self, tmp_path: Path, package_file: str, expected: str) -> None:
        """As in Python's import system, shapes/ wins over shapes.py only when it has an `__init__.py`."""
        (tmp_path / "shapes").mkdir()
        (tmp_path / "shapes" / package_file).write_text("X = 1\n")
        (tmp_path / "shapes.py").write_text("X = 2\n")

        assert_that(resolve_project_module(tmp_path / "client.py", tmp_path, "shapes", 0), equal_to(tmp_path / expected))

    @pytest.mark.parametrize(
        ("module", "level"),
        [
            pytest.param("sibling", 2, id="parent-module"),
            pytest.param(None, 2, id="parent-package"),
        ],
    )
    def test_relative_import_above_relative_root_is_none(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        module: str | None,
        level: int,
    ) -> None:
        """A relative import walking above a relative project root (".") resolves to None."""
        (tmp_path / "sibling.py").write_text("X = 1\n")
        (tmp_path / "__init__.py").write_text("")
        monkeypatch.chdir(tmp_path)

        assert_that(resolve_project_module(Path("top.py"), Path(), module, level), equal_to(None))


class TestImportedProjectNames:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("consumer_source", "expected"),
        [
            pytest.param("from origin import X\n", {"origin.py": frozenset({"X"})}, id="absolute-import"),
            pytest.param("from .origin import X\n", {"origin.py": frozenset({"X"})}, id="relative-import"),
            pytest.param("from origin import X as Z\n", {"origin.py": frozenset({"X"})}, id="aliased-import-records-original-name"),
            pytest.param("lazy from origin import X\n", {"origin.py": frozenset({"X"})}, id="lazy-import"),
            pytest.param("from typing import TypeVar\n", {}, id="stdlib-import-not-recorded"),
        ],
    )
    def test_records_imported_names_against_their_origin_file(
        self,
        tmp_path: Path,
        consumer_source: str,
        expected: dict[str, frozenset[str]],
    ) -> None:
        """A name imported from a project file is recorded against that file, under its declared name."""
        (tmp_path / "origin.py").write_text("X = 1\n")
        (tmp_path / "consumer.py").write_text(consumer_source)

        result = imported_project_names(tmp_path / "consumer.py", tmp_path)

        assert_that(result, equal_to({tmp_path / name: names for name, names in expected.items()}))

    @pytest.mark.parametrize(
        "unparsable_source",
        [
            pytest.param("def (:\n", id="syntax-error"),
            pytest.param('x = "a" t"b"\n', id="invalid-string-then-t-string"),
            pytest.param('x = t"a" t"b"\n', id="valid-t-string-concatenation"),
        ],
    )
    def test_records_nothing_for_a_file_libcst_cannot_parse(self, tmp_path: Path, unparsable_source: str) -> None:
        """A file libcst cannot parse imports nothing, even when it also contains a project import."""
        (tmp_path / "origin.py").write_text("X = 1\n")
        (tmp_path / "unparsable.py").write_text(f"from origin import X\n{unparsable_source}")

        result = imported_project_names(tmp_path / "unparsable.py", tmp_path)

        assert_that(result, equal_to({}))


@pytest.fixture
def module_tree(tmp_path: Path) -> Path:
    """Build pkg/__init__.py and pkg/mod.py (declaring T) under tmp_path."""
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "__init__.py").write_text("X = 1\n")
    (tmp_path / "pkg" / "mod.py").write_text("T = 1\n")
    return tmp_path


class TestImportedModuleAttributeAccess:
    """imported_project_names: names reached as attributes of an imported project module."""

    @pytest.mark.parametrize(
        ("consumer_source", "origin_rel", "expected"),
        [
            pytest.param("import pkg.mod\nx = pkg.mod.T\n", "pkg/mod.py", "T", id="import-dotted"),
            pytest.param("import pkg.mod as m\nx = m.T\n", "pkg/mod.py", "T", id="import-as"),
            pytest.param("from pkg import mod\nx = mod.T\n", "pkg/mod.py", "T", id="from-package-import-module"),
            pytest.param("from . import mod\nx = mod.T\n", "pkg/mod.py", "T", id="from-dot-import-module"),
            pytest.param("from pkg import mod as m\nx = m.T\n", "pkg/mod.py", "T", id="from-import-module-as"),
            pytest.param("import pkg.mod\nx = pkg.X\n", "pkg/__init__.py", "X", id="import-dotted-parent-package"),
            pytest.param("lazy import pkg.mod as m\nx = m.T\n", "pkg/mod.py", "T", id="lazy-import-as"),
            pytest.param("lazy from pkg import mod\nx = mod.T\n", "pkg/mod.py", "T", id="lazy-from-package-import-module"),
        ],
    )
    def test_records_attribute_accessed_through_module_import(
        self,
        module_tree: Path,
        consumer_source: str,
        origin_rel: str,
        expected: str,
    ) -> None:
        """An attribute read through an imported project module is recorded against that module's file."""
        consumer = module_tree / "pkg" / "consumer.py"
        consumer.write_text(consumer_source)

        result = imported_project_names(consumer, module_tree)

        assert_that(sorted(result.get(module_tree / origin_rel, frozenset[str]())), has_item(expected))

    @pytest.mark.parametrize(
        "consumer_source",
        [
            pytest.param(
                "def f():\n    import first as m\n    return m.T\n\n\ndef g():\n    import second as m\n    return m.T\n",
                id="two-functions",
            ),
            pytest.param("try:\n    import first as m\nexcept ImportError:\n    import second as m\nx = m.T\n", id="import-with-fallback"),
            pytest.param("if x:\n    from . import first as m\nelse:\n    from . import second as m\ny = m.T\n", id="from-import"),
        ],
    )
    def test_records_attribute_against_every_module_bound_to_the_name(self, tmp_path: Path, consumer_source: str) -> None:
        """When `m` is bound to first.py in one place and to second.py in another, `m.T` is recorded against both files."""
        first, second = tmp_path / "first.py", tmp_path / "second.py"
        first.write_text("T = 1\n")
        second.write_text("T = 2\n")
        consumer = tmp_path / "consumer.py"
        consumer.write_text(consumer_source)

        result = imported_project_names(consumer, tmp_path)

        assert_that(result, equal_to({first: frozenset({"T"}), second: frozenset({"T"})}))

    @pytest.mark.parametrize(
        "consumer_source",
        [
            pytest.param("import pkg.mod\n", id="module-imported-but-unused"),
            pytest.param("import pkg.mod\nx = other.T\n", id="attribute-on-unimported-name"),
            pytest.param("import typing\nx = typing.TypeVar\n", id="stdlib-module"),
            pytest.param("mod = object()\nx = mod.T\n", id="local-name-shadowing-module-name"),
        ],
    )
    def test_does_not_record_unrelated_attribute_access(self, module_tree: Path, consumer_source: str) -> None:
        """Attribute reads not made through an imported project module record nothing against it."""
        consumer = module_tree / "pkg" / "consumer.py"
        consumer.write_text(consumer_source)

        result = imported_project_names(consumer, module_tree)

        assert_that(result, not_(has_key(module_tree / "pkg" / "mod.py")))


class TestProjectImportGraph:
    """ProjectImportGraph: the names the project imports from each file."""

    @pytest.mark.parametrize(
        ("file", "expected"),
        [
            pytest.param("consumer.py", frozenset[str](), id="imported-by-no-file"),
            pytest.param("origin.py", frozenset({"X", "Y"}), id="names-of-every-importer"),
        ],
    )
    def test_imported_names_are_those_the_other_files_import(self, tmp_path: Path, file: str, expected: frozenset[str]) -> None:
        """The names imported from a file are the union of what each other file of the graph imports from it."""
        (tmp_path / "origin.py").write_text("X = 1\nY = 2\n")
        (tmp_path / "consumer.py").write_text("from origin import X\n")
        (tmp_path / "other.py").write_text("from origin import Y\n")
        graph = ProjectImportGraph([tmp_path / "origin.py", tmp_path / "consumer.py", tmp_path / "other.py"], tmp_path)

        assert_that(graph.imported_names(tmp_path / file), equal_to(expected))

    @pytest.mark.parametrize(
        ("consumer_source", "expected"),
        [
            pytest.param("", frozenset({"Y"}), id="import-removed"),
            pytest.param("from origin import Y\n", frozenset({"Y"}), id="import-changed"),
            pytest.param("from origin import X\nfrom origin import Y\n", frozenset({"X", "Y"}), id="import-added"),
        ],
    )
    def test_refresh_reads_the_imports_of_a_changed_file_again(
        self, tmp_path: Path, consumer_source: str, expected: frozenset[str]
    ) -> None:
        """After consumer.py changes, refresh replaces what the graph knew of its imports with what it imports now."""
        (tmp_path / "origin.py").write_text("X = 1\nY = 2\n")
        (tmp_path / "consumer.py").write_text("from origin import X\n")
        (tmp_path / "other.py").write_text("from origin import Y\n")
        graph = ProjectImportGraph([tmp_path / "origin.py", tmp_path / "consumer.py", tmp_path / "other.py"], tmp_path)
        (tmp_path / "consumer.py").write_text(consumer_source)

        graph.refresh(tmp_path / "consumer.py")

        assert_that(graph.imported_names(tmp_path / "origin.py"), equal_to(expected))

    @pytest.mark.parametrize(
        ("bridge_source", "consumer_source", "expected"),
        [
            pytest.param("from origin import X\n", "", False, id="imported-by-no-file"),
            pytest.param("from origin import X\nY = 1\n", "from bridge import Y\n", False, id="declared-name"),
            pytest.param("from origin import X\n", "from bridge import X\n", True, id="imported-name"),
            pytest.param("from origin import X as Z\n", "from bridge import Z\n", True, id="imported-name-with-as"),
            pytest.param("import os.path\n", "from bridge import os\n", True, id="imported-module"),
            pytest.param("from origin import X\n", "from bridge import *\n", True, id="star-import"),
        ],
    )
    def test_re_exports_tells_whether_a_file_passes_on_an_imported_name(
        self, tmp_path: Path, bridge_source: str, consumer_source: str, *, expected: bool
    ) -> None:
        """bridge.py re-exports when consumer.py imports a name from it that bridge.py imports itself."""
        bridge, consumer = tmp_path / "bridge.py", tmp_path / "consumer.py"
        bridge.write_text(bridge_source)
        consumer.write_text(consumer_source)
        graph = ProjectImportGraph([bridge, consumer], tmp_path)

        assert_that(graph.re_exports(bridge), equal_to(expected))
