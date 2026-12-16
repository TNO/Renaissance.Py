# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Shared fixtures for the tests of the type parameter recipes."""

import textwrap
from functools import partial
from pathlib import Path
lazy from collections.abc import Callable

import pytest
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.convert_type_parameters import ConvertTypeParameters
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters


def _in_memory[R: PythonRefactoring[PythonCstNode]](mocker: MockerFixture, recipe_class: type[R], text: str) -> R:
    """Return a recipe_class for in-memory, dedented source text; `PythonFactory.create` is mocked to parse it."""
    mocker.patch(
        "renaissance.integrations.python.ast.factory.PythonFactory.create",
        return_value=PythonCstNode.load_from_text(textwrap.dedent(text), "x.py"),
    )
    recipe = recipe_class(Path("x.py"))
    recipe.in_memory = True
    return recipe


@pytest.fixture
def create_convert(mocker: MockerFixture) -> Callable[[str], ConvertTypeParameters]:
    """Build a ConvertTypeParameters for in-memory, dedented source text."""
    return partial(_in_memory, mocker, ConvertTypeParameters)


@pytest.fixture
def create_remove_orphaned(mocker: MockerFixture) -> Callable[[str], RemoveOrphanedTypeParameters]:
    """Build a RemoveOrphanedTypeParameters for in-memory, dedented source text."""
    return partial(_in_memory, mocker, RemoveOrphanedTypeParameters)
