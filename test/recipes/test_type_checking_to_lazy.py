# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the TypeCheckingToLazy recipe."""

import runpy
from pathlib import Path

import pytest
from hamcrest import assert_that, equal_to, same_instance
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.type_checking_to_lazy import TypeCheckingToLazy
from renaissance.utils.ruff_utils import run_ruff_format

CONVERTED = [
    pytest.param(
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from typing import LiteralString\n",
        "from typing import TYPE_CHECKING\nlazy from typing import LiteralString\n",
        id="from-import",
    ),
    pytest.param(
        "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import typing as T\n",
        "from typing import TYPE_CHECKING\nlazy import typing as T\n",
        id="import-as",
    ),
    pytest.param(
        "import typing\n\nif typing.TYPE_CHECKING:\n    from typing_extensions import TypeVar\n\nT = TypeVar('T')\n",
        "import typing\n\nlazy from typing_extensions import TypeVar\n\nT = TypeVar('T')\n",
        id="typing-attribute",
    ),
    pytest.param(
        "if False:\n    from typing import LiteralString\n",
        "lazy from typing import LiteralString\n",
        id="if-false",
    ),
    pytest.param(
        "if TYPE_CHECKING:\n    from . import x\n    from ..m import y as z\n    import numpy as np\n\n\ndef f(a: x) -> z: ...\n",
        "lazy from . import x\nlazy from ..m import y as z\nlazy import numpy as np\n\n\ndef f(a: x) -> z: ...\n",
        id="several-imports",
    ),
    pytest.param(
        "if TYPE_CHECKING:\n    import os; import sys\n",
        "lazy import os; lazy import sys\n",
        id="semicolon",
    ),
    pytest.param(
        "if TYPE_CHECKING: import os\n",
        "lazy import os\n",
        id="one-line-block",
    ),
    pytest.param(
        "if TYPE_CHECKING:\n    import os\nx = 1\nif typing.TYPE_CHECKING:\n    import sys\n",
        "lazy import os\nx = 1\nlazy import sys\n",
        id="two-blocks",
    ),
    pytest.param(
        "if TYPE_CHECKING:\n    lazy from typing import LiteralString\n    import os\n",
        "lazy from typing import LiteralString\nlazy import os\n",
        id="already-lazy",
    ),
    pytest.param(
        "# Only for type checkers.\n"
        "if TYPE_CHECKING:  # avoid an import cycle\n"
        "    # shapes imports this module\n"
        "    from shapes import Shape  # re-exported\n"
        "    # between\n"
        "    import os\n",
        "# Only for type checkers.\nlazy from shapes import Shape  # re-exported\n# between\nlazy import os\n",
        id="comments",
    ),
    pytest.param(
        "if TYPE_CHECKING:\n    from a import X\nX = None\n",
        "lazy from a import X\nX = None\n",
        id="name-bound-after-the-block",
    ),
    pytest.param(
        "def f():\n    X = None\n\n\nif TYPE_CHECKING:\n    from a import X\n",
        "def f():\n    X = None\n\n\nlazy from a import X\n",
        id="name-bound-in-a-function",
    ),
]

BOUND_BEFORE = [
    pytest.param("OrderedDict = None\nif TYPE_CHECKING:\n    from collections import OrderedDict\nresult = OrderedDict\n", id="assigned"),
    pytest.param(
        "try:\n"
        "    from missing_module import OrderedDict\n"
        "except ImportError:\n"
        "    OrderedDict = None\n"
        "if TYPE_CHECKING:\n"
        "    from collections import OrderedDict\n"
        "result = OrderedDict\n",
        id="bound-in-try",
    ),
    pytest.param("if TYPE_CHECKING:\n    from collections import OrderedDict as dict\nresult = dict\n", id="builtin"),
    pytest.param("import xml\nif TYPE_CHECKING:\n    import xml.dom\nresult = xml\n", id="package-of-a-submodule"),
]


def create_recipe(mocker: MockerFixture, source: str) -> TypeCheckingToLazy:
    """Return a TypeCheckingToLazy that runs in memory on source."""
    mocker.patch(
        "renaissance.integrations.python.ast.factory.PythonFactory.create",
        return_value=PythonCstNode.load_from_text(source),
    )
    recipe = TypeCheckingToLazy(Path("x.py"))
    recipe.in_memory = True
    return recipe


def run_recipe(mocker: MockerFixture, source: str) -> str:
    """Run TypeCheckingToLazy in memory on source and return the resulting code."""
    recipe = create_recipe(mocker, source)
    recipe.run()
    return recipe.apply_to_string()


class TestTypeCheckingToLazy:
    """Tests for TypeCheckingToLazy.run."""

    @pytest.mark.parametrize(("source", "expected"), CONVERTED)
    def test_converts_the_block_to_lazy_imports(self, mocker: MockerFixture, source: str, expected: str) -> None:
        """Each import of a module-level TYPE_CHECKING block becomes a lazy import, and the if is removed."""
        assert_that(run_recipe(mocker, source), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("if TYPE_CHECKING:\n    import os\n    import sys\nif False:\n    from a import b, c\n", 3, id="two-blocks"),
            pytest.param("if TYPE_CHECKING:\n    import os\n    X = int\n", 0, id="block-left-unchanged"),
        ],
    )
    def test_counts_the_imports_of_the_converted_blocks(self, mocker: MockerFixture, source: str, expected: int) -> None:
        """Each import statement of a converted block counts once, however many names it imports."""
        recipe = create_recipe(mocker, source)
        recipe.run()
        assert_that(recipe.lazy_imports, equal_to(expected))

    @pytest.mark.parametrize("converted", [pytest.param(case.values[1], id=case.id) for case in CONVERTED])
    def test_converted_code_compiles_and_stays_unchanged(self, mocker: MockerFixture, converted: str) -> None:
        """The converted code compiles, and running the recipe on it again changes nothing."""
        compile(converted, "x.py", "exec")
        assert_that(run_recipe(mocker, converted), equal_to(converted))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(
                "if TYPE_CHECKING:\n    from a import (  # names\n        B,\n        C,  # the C\n    )\n",
                "lazy from a import (  # names\n    B,\n    C,  # the C\n)\n",
                id="multi-line-import",
            ),
            pytest.param(
                "if TYPE_CHECKING:\n    import os\n    # last\n",
                "lazy import os\n# last\n",
                id="last-comment",
            ),
        ],
    )
    def test_ruff_format_corrects_the_indentation(self, mocker: MockerFixture, tmp_path: Path, source: str, expected: str) -> None:
        """The converted code compiles, and ruff format corrects the indentation it was left with."""
        converted = run_recipe(mocker, source)
        compile(converted, "x.py", "exec")
        file = tmp_path / "x.py"
        file.write_text(converted)
        run_ruff_format([file])
        assert_that(file.read_text(), equal_to(expected))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("if TYPE_CHECKING:\n    from typing import Protocol\nelse:\n    Protocol = object\n", id="else"),
            pytest.param("if TYPE_CHECKING:\n    import os\nelif DEBUG:\n    import sys\n", id="elif"),
            pytest.param("if TYPE_CHECKING:\n    import os\n    X = int\n", id="other-statement"),
            pytest.param("if TYPE_CHECKING:\n    import os\n    from a import *\n", id="star-import"),
            pytest.param("if TYPE_CHECKING:\n    from __future__ import annotations\n", id="future-import"),
            pytest.param("def f():\n    if TYPE_CHECKING:\n        import os\n", id="in-function"),
            pytest.param("try:\n    if TYPE_CHECKING:\n        import os\nexcept ImportError:\n    pass\n", id="in-try"),
            pytest.param("import typing as t\n\nif t.TYPE_CHECKING:\n    import os\n", id="module-alias"),
            *BOUND_BEFORE,
        ],
    )
    def test_leaves_the_code_unchanged(self, mocker: MockerFixture, source: str) -> None:
        """A block with an else, a statement that cannot be lazy, a name already bound, or not at module level stays as it is."""
        assert_that(run_recipe(mocker, source), equal_to(source))

    @pytest.mark.parametrize("source", BOUND_BEFORE)
    def test_names_keep_their_value_at_runtime(self, mocker: MockerFixture, tmp_path: Path, source: str) -> None:
        """A name that is bound before the block has the same value after the recipe as before it."""
        file = tmp_path / "x.py"
        values: list[object] = []
        for code in (source, run_recipe(mocker, source)):
            file.write_text(code)
            values.append(runpy.run_path(str(file), init_globals={"TYPE_CHECKING": False})["result"])
        assert_that(values[1], same_instance(values[0]))

    @pytest.mark.parametrize("before", [pytest.param("", id="block-first"), pytest.param("x = 1\n", id="block-after-a-statement")])
    def test_leaves_a_file_with_a_byte_order_mark_unchanged(self, tmp_path: Path, before: str) -> None:
        """A block in a file that starts with a UTF-8 byte order mark stays, and no import is counted."""
        source = f"\ufeff{before}if TYPE_CHECKING:\n    import os\n"
        file = tmp_path / "x.py"
        file.write_text(source)
        recipe = TypeCheckingToLazy(file)
        recipe.run()
        assert_that(file.read_text(), equal_to(source))
        assert_that(recipe.lazy_imports, equal_to(0))
