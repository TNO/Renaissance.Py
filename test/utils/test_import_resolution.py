# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for renaissance.utils.import_resolution."""

import ast
from pathlib import Path
from typing import cast

import libcst as cst
import pytest
from hamcrest import assert_that, equal_to, has_item, has_key, none, not_, not_none

from renaissance.utils.import_resolution import (
    ProjectImportGraph,
    from_import_binding,
    from_import_sources,
    import_from_module,
    imported_project_names,
    imports_name_conditionally,
    rebase_relative_module,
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


class TestRebaseRelativeModule:
    """Tests for rebase_relative_module."""

    @pytest.mark.parametrize(
        ("via", "origin_file", "origin_import", "expected"),
        [
            pytest.param("from .file_1 import T", "file_1.py", "from ._compat import X", "._compat", id="same-dir"),
            pytest.param("from .sub.file_1 import T", "sub/file_1.py", "from ._compat import X", ".sub._compat", id="origin-in-subpackage"),
            pytest.param("from .sub.file_1 import T", "sub/file_1.py", "from .._compat import X", "._compat", id="origin-climbs-back"),
            pytest.param("from .file_1 import T", "file_1.py", "from .._compat import X", ".._compat", id="origin-climbs-above-via"),
            pytest.param("from .sub import T", "sub/__init__.py", "from ._compat import X", ".sub._compat", id="origin-is-package"),
            pytest.param("from . import T", "__init__.py", "from ._compat import X", "._compat", id="origin-is-current-package"),
            pytest.param("from pkg.file_1 import T", "pkg/file_1.py", "from ._compat import X", "pkg._compat", id="absolute-via"),
            pytest.param("from .file_1 import T", "file_1.py", "from typing import X", "typing", id="absolute-import"),
            pytest.param("from .file_1 import T", "file_1.py", "from . import X", ".", id="origin-imports-its-own-package"),
            pytest.param("from file_1 import T", "file_1.py", "from ._compat import X", None, id="origin-at-top-level"),
        ],
    )
    def test_rebase(self, via: str, origin_file: str, origin_import: str, expected: str | None) -> None:
        """The origin's `from <module> import` is rewritten to name the same module from the importing file, or None."""
        via_stmt = cast("ast.ImportFrom", ast.parse(via).body[0])
        origin_stmt = cast("ast.ImportFrom", ast.parse(origin_import).body[0])

        rebased = rebase_relative_module(via_stmt.module, via_stmt.level, Path(origin_file), origin_stmt.module, origin_stmt.level)

        assert_that(rebased, equal_to(expected))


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
    """ProjectImportGraph: the order origins and importers are processed in, and the names imported from each file."""

    @pytest.mark.parametrize(
        ("sources", "expected"),
        [
            pytest.param(
                {"a.py": "from b import X\n", "b.py": "from c import X\n", "c.py": "from d import X\n", "d.py": "X = 1\n"},
                [["d.py"], ["c.py"], ["b.py"], ["a.py"]],
                id="chain",
            ),
            pytest.param(
                {"a.py": "from b import X\n", "b.py": "from c import Y\nX = 1\n", "c.py": "from b import X\nY = 1\n"},
                [["b.py", "c.py"], ["a.py"]],
                id="cycle-grouped-before-its-importer",
            ),
        ],
    )
    def test_processing_order_puts_origins_before_their_importers(
        self,
        tmp_path: Path,
        sources: dict[str, str],
        expected: list[list[str]],
    ) -> None:
        """Each group of files comes before every file importing from it, and a cycle forms one group in file order."""
        for name, source in sources.items():
            (tmp_path / name).write_text(source)

        graph = ProjectImportGraph([tmp_path / name for name in sources], tmp_path)

        assert_that(graph.processing_order(), equal_to([[tmp_path / name for name in group] for group in expected]))

    @pytest.mark.parametrize(
        ("rewritten_consumer", "expected"),
        [
            pytest.param("from origin import X\n", frozenset({"X", "Y"}), id="unchanged"),
            pytest.param("X = 1\n", frozenset({"Y"}), id="import-dropped"),
        ],
    )
    def test_imported_names_follow_a_refreshed_importer(self, tmp_path: Path, rewritten_consumer: str, expected: frozenset[str]) -> None:
        """After an importer is rewritten and refreshed, the names imported from its origin are read from its new source."""
        (tmp_path / "origin.py").write_text("X = 1\nY = 2\n")
        (tmp_path / "consumer.py").write_text("from origin import X\n")
        (tmp_path / "other.py").write_text("from origin import Y\n")
        graph = ProjectImportGraph([tmp_path / "origin.py", tmp_path / "consumer.py", tmp_path / "other.py"], tmp_path)

        (tmp_path / "consumer.py").write_text(rewritten_consumer)
        graph.refresh(tmp_path / "consumer.py")

        assert_that(graph.imported_names(tmp_path / "origin.py"), equal_to(expected))


class TestFromImportSources:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("from a.b import X\n", {"X": ("a.b", 0)}, id="absolute"),
            pytest.param("from ..pkg import X as Y\n", {"Y": ("pkg", 2)}, id="relative-alias-keys-the-bound-name"),
            pytest.param("from . import x\n", {"x": ("", 1)}, id="bare-relative"),
            pytest.param("import os.path\n", {"os": None}, id="plain-import-binds-the-top-package"),
            pytest.param("lazy from a.b import X\n", {"X": ("a.b", 0)}, id="lazy-from"),
            pytest.param("lazy import os.path\n", {"os": None}, id="lazy-plain-import"),
            pytest.param("class C: ...\n", {"C": None}, id="class"),
            pytest.param("from a import X\nX = 1\n", {"X": None}, id="later-assignment-rebinds"),
        ],
    )
    def test_maps_each_bound_name_to_its_from_import(self, source: str, expected: dict[str, tuple[str, int] | None]) -> None:
        """Verify a name maps to its `from` import's (module, level), or to None when anything else binds it last."""
        assert_that(from_import_sources(cst.parse_module(source)), equal_to(expected))


class TestFromImportBinding:
    """See module docstring."""

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("from a import X as Y\n", id="eager"),
            pytest.param("lazy from a import X as Y\n", id="lazy"),
        ],
    )
    def test_returns_the_import_and_alias_binding_the_name(self, source: str) -> None:
        """Verify the alias that binds an aliased name is returned with its import statement."""
        binding = from_import_binding(cst.parse_module(source), "Y")

        assert_that(binding, not_none())
        statement, alias = cast("tuple[cst.ImportFrom, cst.ImportAlias]", binding)
        assert_that(alias.evaluated_name, equal_to("X"))
        assert_that(import_from_module(statement), equal_to("a"))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("from a import X\nX = 1\n", id="rebound-by-assignment"),
            pytest.param("import X\n", id="plain-import"),
            pytest.param("A = 1\n", id="not-imported"),
        ],
    )
    def test_is_none_when_no_from_import_binds_the_name_last(self, source: str) -> None:
        """Verify None is returned when another statement binds the name, or nothing does."""
        assert_that(from_import_binding(cst.parse_module(source), "X"), none())


class TestImportsNameConditionally:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("if TYPE_CHECKING:\n    from typing import TypeVar\n", True, id="under-if"),
            pytest.param(
                "try:\n    from typing import TypeVar\nexcept ImportError:\n    from typing_extensions import TypeVar\n",
                True,
                id="under-try",
            ),
            pytest.param("if sys.version_info >= (3, 15):\n    lazy from typing import TypeVar\n", True, id="lazy-under-if"),
            pytest.param("from typing import TypeVar\n", False, id="unconditional"),
            pytest.param("if TYPE_CHECKING:\n    from typing import ParamSpec\n", False, id="other-name"),
        ],
    )
    def test_detects_an_import_of_the_name_inside_a_module_level_if_or_try(self, source: str, *, expected: bool) -> None:
        """Verify only an import of the name inside a module-level `if` or `try` counts."""
        assert_that(imports_name_conditionally(cst.parse_module(source), "TypeVar"), equal_to(expected))
