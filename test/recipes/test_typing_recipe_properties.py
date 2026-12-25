# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Properties that every typing recipe has on any module."""

import tempfile
from pathlib import Path
lazy from collections.abc import Sequence

import pytest
from hamcrest import assert_that, equal_to
from hypothesis import given, settings
from hypothesis import strategies as st

from renaissance.project.python_project import PythonProject
from renaissance.recipes.convert_type_parameters import ConvertTypeParameters
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters
from renaissance.recipes.self_type import SelfType
from renaissance.recipes.type_checking_to_lazy import TypeCheckingToLazy

type _Recipe = type[ConvertTypeParameters | PrivateTypeParameterCheck | RemoveOrphanedTypeParameters | SelfType | TypeCheckingToLazy]

IMPORTS = """from collections.abc import Callable
from typing import TYPE_CHECKING, Generic, ParamSpec, TypeVar, TypeVarTuple
"""
DECLARATIONS = (
    'T = TypeVar("T")',
    'B = TypeVar("B", bound=int)',
    'D = TypeVar("D", default=int)',
    'E = TypeVar("E", default=T)',
    'P = ParamSpec("P")',
    'Ts = TypeVarTuple("Ts")',
    'ShapeT = TypeVar("ShapeT", bound="Shape")',
)
BLOCKS = (
    "if TYPE_CHECKING:\n    from os import PathLike",
    "def plain(x: int) -> int: ...",
    "def one(x: T) -> T: ...",
    "def two(x: T, y: B) -> T: ...",
    "def default(x: D) -> D: ...",
    "def call(f: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T: ...",
    "def variadic(*args: *Ts) -> tuple[*Ts]: ...",
    "def outer(x: T) -> T:\n    def inner(y: T) -> T: ...",
    "def private[_K, _V](x: dict[_K, _V]) -> _K: ...",
    "class Shape:\n    def copy(self: ShapeT) -> ShapeT: ...",
    "class Box(Generic[T]):\n    def get(self) -> T: ...",
    "class Bag[_T]:\n    def add(self, x: _T, y: T) -> T: ...",
)


def _module(declarations: Sequence[str], blocks: Sequence[str]) -> str:
    """Return a module with declarations and blocks, which can use a name that is not declared."""
    return "\n\n\n".join([IMPORTS + "\n".join(["", *declarations]), *blocks]) + "\n"


def _run(source: str, recipe_class: _Recipe) -> str:
    """Return source as the recipe leaves it, in a project of one file that supports Python 3.13 and later."""
    with tempfile.TemporaryDirectory() as directory:
        file = Path(directory) / "x.py"
        file.write_text(source)
        recipe = recipe_class(file)
        if isinstance(recipe, (SelfType, ConvertTypeParameters)):
            recipe.min_python = (3, 13)
        if isinstance(recipe, RemoveOrphanedTypeParameters):
            recipe.project = PythonProject(Path(directory))
        recipe.run()
        return file.read_text()


@pytest.mark.parametrize(
    "recipe_class",
    [
        pytest.param(SelfType, id="self-type"),
        pytest.param(ConvertTypeParameters, id="convert"),
        pytest.param(RemoveOrphanedTypeParameters, id="orphaned"),
        pytest.param(PrivateTypeParameterCheck, id="private"),
        pytest.param(TypeCheckingToLazy, id="lazy"),
    ],
)
@settings(max_examples=50, deadline=None)
@given(
    declarations=st.lists(st.sampled_from(DECLARATIONS), unique=True),
    blocks=st.lists(st.sampled_from(BLOCKS), unique=True, max_size=5),
)
def test_result_is_valid_and_a_second_run_changes_nothing(recipe_class: _Recipe, declarations: list[str], blocks: list[str]) -> None:
    """The recipe leaves code that compiles, and running it again on that code changes nothing."""
    once = _run(_module(declarations, blocks), recipe_class)

    compile(once, "x.py", "exec")
    assert_that(_run(once, recipe_class), equal_to(once))
