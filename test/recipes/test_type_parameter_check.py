# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""End-to-end tests for TypeParameterCheck, which runs the three type parameter recipes on a file."""

import textwrap
lazy from pathlib import Path

import pytest
from hamcrest import assert_that, contains_string, equal_to, not_
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.type_parameter_check import TypeParameterCheck


def _run(path: Path, source: str) -> str:
    """Write dedented source to path, run TypeParameterCheck on it, and return the file's new text."""
    path.write_text(textwrap.dedent(source))
    TypeParameterCheck(path).run()
    return path.read_text()


class TestTypeParameterCheck:
    """See module docstring."""

    @pytest.mark.parametrize(
        "signature",
        [
            pytest.param("def b(x: T) -> T:", id="legacy-signature"),
            pytest.param("def b[T](x: T) -> T:", id="ruff-style-leftover"),
        ],
    )
    def test_converts_then_removes_the_declaration(self, tmp_path: Path, signature: str) -> None:
        """Verify the type parameter is added where missing, then the now-orphaned declaration is removed."""
        output = _run(
            tmp_path / "x.py",
            f"""
            from typing import TypeVar
            T = TypeVar('T')

            {signature}
                return x
            """,
        )

        assert_that(output, contains_string("def b[T](x: T) -> T:"))
        assert_that(output, not_(contains_string("T = TypeVar")))

    def test_keeps_declaration_still_used_by_a_generic_class(self, tmp_path: Path) -> None:
        """Verify a standalone function is converted, and the declaration a Generic[...] base still needs is kept."""
        output = _run(
            tmp_path / "x.py",
            """
            from typing import Generic, TypeVar
            T = TypeVar('T')

            class Box(Generic[T]):
                def get(self, x: T) -> T:
                    return x

            def first(items: list[T]) -> T:
                return items[0]
            """,
        )

        assert_that(output, contains_string("def first[T](items: list[T]) -> T:"))
        assert_that(output, contains_string("T = TypeVar('T')"))
        assert_that(output, contains_string("    def get(self, x: T) -> T:"))

    def test_localizes_then_converts(self, tmp_path: Path) -> None:
        """Verify an imported TypeVar is localized, then converted, and its local declaration removed."""
        (tmp_path / "file_1.py").write_text('from typing import TypeVar\nT = TypeVar("T")\ndef a(x: T) -> T:\n    return x\n')

        output = _run(tmp_path / "file_2.py", "from file_1 import T\ndef b(x: T) -> T:\n    return x\n")

        assert_that(output, contains_string("def b[T](x: T) -> T:"))
        assert_that(output, not_(contains_string("T = TypeVar")))
        assert_that(output, not_(contains_string("from file_1 import T")))

    @pytest.mark.parametrize(
        ("source", "parses"),
        [
            pytest.param("x = 1\n", 1, id="nothing-to-change"),
            pytest.param("from typing import TypeVar\nT = TypeVar('T')\ndef b(x: T) -> T:\n    return x\n", 3, id="converted"),
        ],
    )
    def test_parses_the_file_once_and_after_each_commit(self, tmp_path: Path, mocker: MockerFixture, source: str, parses: int) -> None:
        """Verify the file is parsed once, and again only when a recipe commits a change; each recipe reuses the tree before it."""
        load = mocker.spy(PythonCstNode, "load")

        _run(tmp_path / "x.py", source)

        assert_that(load.call_count, equal_to(parses))
