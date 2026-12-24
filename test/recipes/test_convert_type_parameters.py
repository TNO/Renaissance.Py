# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for ConvertTypeParameters."""

lazy from pathlib import Path

import pytest
from hamcrest import assert_that, empty, equal_to

from renaissance.recipes.convert_type_parameters import ConvertTypeParameters
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.type_parameter_rules import UnsafeReason

DECLARATION = 'from typing import Generic, TypeVar\n\nT = TypeVar("T")\n\n\n'


def _run(source: str, directory: Path) -> ConvertTypeParameters:
    """Run the recipe in memory on a file in directory with source, and return the recipe."""
    file = directory / "x.py"
    file.write_text(source)
    recipe = ConvertTypeParameters(file)
    recipe.in_memory = True
    recipe.run()
    return recipe


class TestConvertTypeParameters:
    """Tests for ConvertTypeParameters.run."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("def first(x: T) -> T: ...\n", "def first[T](x: T) -> T: ...\n", id="function"),
            pytest.param("async def first(x: T) -> T: ...\n", "async def first[T](x: T) -> T: ...\n", id="async-function"),
            pytest.param("def first(x: list[T]) -> int: ...\n", "def first[T](x: list[T]) -> int: ...\n", id="only-a-parameter"),
            pytest.param("def first() -> list[T]: ...\n", "def first[T]() -> list[T]: ...\n", id="only-the-return-type"),
            pytest.param('def first(x: "list[T]") -> "T": ...\n', 'def first[T](x: "list[T]") -> "T": ...\n', id="strings"),
            pytest.param(
                "class Shape:\n    def first(self, x: T) -> T: ...\n",
                "class Shape:\n    def first[T](self, x: T) -> T: ...\n",
                id="method",
            ),
            pytest.param(
                "def first(x: T) -> T: ...\ndef last(x: T) -> T: ...\n",
                "def first[T](x: T) -> T: ...\ndef last[T](x: T) -> T: ...\n",
                id="two-functions",
            ),
        ],
    )
    def test_adds_a_type_parameter(self, tmp_path: Path, source: str, expected: str) -> None:
        """Each function with the TypeVar in its signature gets a type parameter, and the declaration stays."""
        assert_that(_run(DECLARATION + source, tmp_path).apply_to_string(), equal_to(DECLARATION + expected))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(
                "def outer(x: T) -> T:\n    def inner(y: T) -> T: ...\n",
                "def outer[T](x: T) -> T:\n    def inner(y: T) -> T: ...\n",
                id="both-signatures",
            ),
            pytest.param(
                "def outer(x: int) -> int:\n    def inner(y: T) -> T: ...\n",
                "def outer(x: int) -> int:\n    def inner[T](y: T) -> T: ...\n",
                id="only-the-inner-signature",
            ),
        ],
    )
    def test_converts_the_outermost_function_that_uses_the_name(self, tmp_path: Path, source: str, expected: str) -> None:
        """A function inside a converted one sees its type parameter, so it does not get its own."""
        assert_that(_run(DECLARATION + source, tmp_path).apply_to_string(), equal_to(DECLARATION + expected))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("def first[T](x: T) -> T: ...\n", id="own-type-parameter"),
            pytest.param("class Box[T]:\n    def first(self, x: T) -> T: ...\n", id="type-parameter-of-the-class"),
            pytest.param("def first(x: int) -> None:\n    y: list[T] = []\n", id="used-only-in-the-body"),
            pytest.param("Pair = tuple[T, T]\n", id="type-alias"),
        ],
    )
    def test_ignores_code_without_the_name_in_a_signature(self, tmp_path: Path, source: str) -> None:
        """Code that does not use the declared TypeVar in a signature is not changed and has no outcome."""
        recipe = _run(DECLARATION + source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(DECLARATION + source))
        assert_that(recipe.outcomes, empty())

    def test_leaves_a_method_of_a_generic_class_unchanged(self, tmp_path: Path) -> None:
        """In a class that is generic over the TypeVar, the methods use the type parameter of the class."""
        source = f"{DECLARATION}class Box(Generic[T]):\n    def first(self, x: T) -> T: ...\n"
        recipe = _run(source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=False, reason=UnsafeReason.CLASS_IS_GENERIC)]))

    def test_records_each_converted_function(self, tmp_path: Path) -> None:
        """A converted function is a changed outcome with its name."""
        recipe = _run(f"{DECLARATION}def first(x: T) -> T: ...\n", tmp_path)
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=True)]))
