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

IMPORTS = "from collections.abc import Callable\nfrom typing import Generic, ParamSpec, TypeVar, TypeVarTuple, Unpack\n\n"
DECLARATION = f'{IMPORTS}T = TypeVar("T")\n\n\n'


def _run(source: str, directory: Path, min_python: tuple[int, int] = (3, 12)) -> ConvertTypeParameters:
    """Run the recipe in memory on a file in directory with source, for a project with min_python; return the recipe."""
    file = directory / "x.py"
    file.write_text(source)
    recipe = ConvertTypeParameters(file)
    recipe.in_memory = True
    recipe.min_python = min_python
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

    @pytest.mark.parametrize(
        ("declaration", "expected"),
        [
            pytest.param('T = TypeVar("T", bound=int)', "def first[T: int](x: T) -> T: ...\n", id="bound"),
            pytest.param('T = TypeVar("T", bound="Shape")', 'def first[T: "Shape"](x: T) -> T: ...\n', id="bound-in-a-string"),
            pytest.param('T = TypeVar("T", int, str)', "def first[T: (int, str)](x: T) -> T: ...\n", id="constraints"),
            pytest.param('T = TypeVar("T", default=int)', "def first[T = int](x: T) -> T: ...\n", id="default"),
            pytest.param('T = TypeVar("T", covariant=True)', "def first[T](x: T) -> T: ...\n", id="variance"),
            pytest.param('T = TypeVar("T", bound=int, default=int)', "def first[T: int = int](x: T) -> T: ...\n", id="bound-and-default"),
            pytest.param(
                'T = TypeVar("T", int, str, default=int)', "def first[T: (int, str) = int](x: T) -> T: ...\n", id="constraints-and-default"
            ),
            pytest.param('T = TypeVar("T", covariant=True, bound=int)', "def first[T: int](x: T) -> T: ...\n", id="variance-and-bound"),
        ],
    )
    def test_keeps_the_arguments_of_a_type_variable(self, tmp_path: Path, declaration: str, expected: str) -> None:
        """The bound, constraints and default go into the type parameter; variance has no meaning for a function."""
        source = f"{IMPORTS}{declaration}\n"
        recipe = _run(f"{source}def first(x: T) -> T: ...\n", tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(source + expected))

    @pytest.mark.parametrize(
        ("declaration", "function", "expected"),
        [
            pytest.param(
                'P = ParamSpec("P")',
                "def run(f: Callable[P, int], *args: P.args, **kwargs: P.kwargs) -> int: ...\n",
                "def run[**P](f: Callable[P, int], *args: P.args, **kwargs: P.kwargs) -> int: ...\n",
                id="param-spec",
            ),
            pytest.param(
                'P = ParamSpec("P", default=[int, str])',
                "def run(f: Callable[P, int]) -> int: ...\n",
                "def run[**P = [int, str]](f: Callable[P, int]) -> int: ...\n",
                id="param-spec-with-a-default",
            ),
            pytest.param(
                'Ts = TypeVarTuple("Ts")',
                "def run(*args: *Ts) -> tuple[*Ts]: ...\n",
                "def run[*Ts](*args: *Ts) -> tuple[*Ts]: ...\n",
                id="type-var-tuple",
            ),
            pytest.param(
                'Ts = TypeVarTuple("Ts", default=Unpack[tuple[int]])',
                "def run(*args: *Ts) -> None: ...\n",
                "def run[*Ts = Unpack[tuple[int]]](*args: *Ts) -> None: ...\n",
                id="type-var-tuple-with-a-default",
            ),
        ],
    )
    def test_converts_each_kind_of_type_variable(self, tmp_path: Path, declaration: str, function: str, expected: str) -> None:
        """A ParamSpec becomes `**P` and a TypeVarTuple becomes `*Ts`."""
        source = f"{IMPORTS}{declaration}\n"
        recipe = _run(source + function, tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(source + expected))

    def test_keeps_a_function_when_the_project_cannot_use_a_default(self, tmp_path: Path) -> None:
        """A type parameter with a default is a syntax error before Python 3.13."""
        source = f'{IMPORTS}T = TypeVar("T", default=int)\ndef first(x: T) -> T: ...\n'
        recipe = _run(source, tmp_path, min_python=(3, 12))
        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=False, reason=UnsafeReason.DEFAULT_NEEDS_NEWER_PYTHON)]))
