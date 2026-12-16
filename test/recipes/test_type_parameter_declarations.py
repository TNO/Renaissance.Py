# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for renaissance.recipes.type_parameter_declarations."""

from typing import cast
lazy from pathlib import Path

import libcst as cst
import pytest
from hamcrest import assert_that, equal_to

from renaissance.recipes.type_parameter_declarations import declaration_argument_names, imported_type_param_declarations


class TestDeclarationArgumentNames:
    """Tests for declaration_argument_names."""

    @pytest.mark.parametrize(
        ("declaration", "expected"),
        [
            pytest.param('T = TypeVar("T")', set[str](), id="the-type-parameters-own-name-is-skipped"),
            pytest.param('T = TypeVar("T", bound=Shape)', {"Shape"}, id="keyword-argument"),
            pytest.param('T = TypeVar("T", Shape, Other)', {"Shape", "Other"}, id="constraints"),
            pytest.param('T = TypeVar("T", bound=np.integer)', {"np"}, id="attribute-reads-only-its-root"),
            pytest.param('T = TypeVar("T", bound="Shape")', {"Shape"}, id="string-is-a-forward-reference"),
            pytest.param('T = TypeVar("T", bound="not valid(")', set[str](), id="string-that-is-not-an-expression"),
            pytest.param('T = TypeVar("T", int, str)', set[str](), id="built-ins-are-left-out"),
            pytest.param('T = TypeVar("T", **options)', {"options"}, id="mapping-argument"),
        ],
    )
    def test_returns_the_non_builtin_names_the_arguments_use(self, declaration: str, expected: set[str]) -> None:
        """Verify the names the arguments read are returned, with the declared name and the built-ins left out."""
        line = cast("cst.SimpleStatementLine", cst.parse_statement(declaration))

        assert_that(declaration_argument_names(cast("cst.Assign", line.body[0])), equal_to(expected))


class TestImportedTypeParamDeclarations:
    """Tests for imported_type_param_declarations."""

    @pytest.mark.parametrize(
        ("main_source", "excluded", "expected"),
        [
            pytest.param("from shapes import T\n", [], ["T"], id="from-import"),
            pytest.param("from .shapes import T\n", [], ["T"], id="relative-import"),
            pytest.param("from shapes import Number\n", [], [], id="not-a-type-parameter"),
            pytest.param("from shapes import T as U\n", [], [], id="aliased-import"),
            pytest.param("if TYPE_CHECKING:\n    from shapes import T\n", [], [], id="import-inside-a-block"),
            pytest.param("from typing import T\n", [], [], id="not-a-project-file"),
            pytest.param("from shapes import T\n", ["shapes.py"], [], id="excluded-origin"),
        ],
    )
    def test_returns_the_declarations_of_the_names_imported_from_project_files(
        self, tmp_path: Path, main_source: str, excluded: list[str], expected: list[str]
    ) -> None:
        """Verify a top-level, unaliased import of a type parameter from a project file that is not excluded is returned."""
        (tmp_path / "shapes.py").write_text('from typing import TypeVar\n\nNumber = int\nT = TypeVar("T", bound=int)\n')
        (tmp_path / "main.py").write_text(main_source)

        declarations = imported_type_param_declarations(tmp_path / "main.py", tmp_path, frozenset(tmp_path / name for name in excluded))

        assert_that(list(declarations), equal_to(expected))
        for module, declaration in declarations.values():
            assert_that(module.code_for_node(declaration), equal_to('T = TypeVar("T", bound=int)'))
