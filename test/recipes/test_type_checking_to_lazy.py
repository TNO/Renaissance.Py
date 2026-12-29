# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the TypeCheckingToLazy recipe."""

import runpy
from pathlib import Path

import pytest
from hamcrest import assert_that, empty, equal_to, same_instance
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.type_checking_to_lazy import TypeCheckingToLazy
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.utils.ruff_utils import RuffCleanup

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
        "lazy import sys\nlazy import os\nx = 1\n",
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
        "def f():\n    X = None\nif TYPE_CHECKING:\n    from a import X\n",
        "lazy from a import X\ndef f():\n    X = None\n",
        id="name-bound-in-a-function",
    ),
    pytest.param(
        "import os\ndef f(): ...\nif TYPE_CHECKING:\n    from a import X\ny = 1\n",
        "import os\nlazy from a import X\ndef f(): ...\ny = 1\n",
        id="block-after-a-function",
    ),
    pytest.param(
        "import os  # paths\nx = 1\nif TYPE_CHECKING:\n    from a import X  # noqa: F401\n    # between\n    import b  # last\ny = 1\n",
        "import os  # paths\nlazy from a import X  # noqa: F401\n# between\nlazy import b  # last\nx = 1\ny = 1\n",
        id="comments-after-code",
    ),
    pytest.param(
        "import os\nx = 1\nif TYPE_CHECKING:\n    import a\ny = 1\nif TYPE_CHECKING:\n    import b\nz = 1\n",
        "import os\nlazy import a\nlazy import b\nx = 1\ny = 1\nz = 1\n",
        id="two-blocks-after-code",
    ),
    pytest.param(
        "import os\nx = 1\nimport re\nif TYPE_CHECKING:\n    import a\n",
        "import os\nlazy import a\nx = 1\nimport re\n",
        id="import-after-code",
    ),
    pytest.param(
        "import os; x = 1\nif TYPE_CHECKING:\n    import a\n",
        "import os\nlazy import a; x = 1\n",
        id="code-on-the-line-of-the-last-import",
    ),
    pytest.param(
        "import os; x = 1  # one\nif TYPE_CHECKING:\n    import a\n",
        "import os\nlazy import a; x = 1  # one\n",
        id="code-and-comment-on-the-line-of-the-last-import",
    ),
    pytest.param(
        '"""Shapes."""\n@cache\ndef f(): ...\nif False:\n    import a\ny = 1\n',
        '"""Shapes."""\nlazy import a\n@cache\ndef f(): ...\ny = 1\n',
        id="docstring-and-decorator-without-imports",
    ),
    pytest.param(
        '"""Shapes."""\n__all__ = ["f"]\nimport os\ntry:\n    import a\nexcept OSError:\n    pass\nif TYPE_CHECKING:\n    import b\n',
        '"""Shapes."""\n__all__ = ["f"]\nimport os\ntry:\n    import a\nexcept OSError:\n    pass\nlazy import b\n',
        id="block-at-the-top",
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


def _converted(statement: str) -> Outcome:
    """Return the outcome of an import statement that became lazy."""
    return Outcome(statement, changed=True)


def _kept(statement: str, reason: UnsafeReason) -> Outcome:
    """Return the outcome of an import statement that stays in its block for reason."""
    return Outcome(statement, changed=False, reason=reason)


def run_recipe(mocker: MockerFixture, source: str) -> str:
    """Run TypeCheckingToLazy in memory on source and return the resulting code."""
    recipe = create_recipe(mocker, source)
    recipe.run()
    return recipe.apply_to_string()


class TestTypeCheckingToLazy:
    """Tests for TypeCheckingToLazy.run."""

    @pytest.mark.parametrize(("source", "expected"), CONVERTED)
    def test_converts_the_block_to_lazy_imports(self, mocker: MockerFixture, source: str, expected: str) -> None:
        """Each import of a module-level TYPE_CHECKING block becomes a lazy import at the top of the module, and the if is removed."""
        assert_that(run_recipe(mocker, source), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "outcomes"),
        [
            pytest.param("if TYPE_CHECKING:\n    from a import b, c\n", [_converted("from a import b, c")], id="one-import"),
            pytest.param("if TYPE_CHECKING:\n    lazy import os\n", [_converted("import os")], id="already-lazy"),
            pytest.param(
                "if TYPE_CHECKING:\n    import os\n    import sys\nif False:\n    import re\n",
                [_converted("import os"), _converted("import sys"), _converted("import re")],
                id="two-blocks",
            ),
            pytest.param(
                "if TYPE_CHECKING:\n    import os\nelse:\n    os = None\n", [_kept("import os", UnsafeReason.BLOCK_HAS_ELSE)], id="else"
            ),
            pytest.param(
                "if TYPE_CHECKING:\n    import os\nelif DEBUG:\n    import sys\n",
                [_kept("import os", UnsafeReason.BLOCK_HAS_ELSE)],
                id="elif",
            ),
            pytest.param(
                "if TYPE_CHECKING:\n    import os\n    X = int\n",
                [_kept("import os", UnsafeReason.OTHER_CODE_IN_BLOCK)],
                id="other-statement",
            ),
            pytest.param(
                "if TYPE_CHECKING:\n    import os\n    from a import *\n",
                [_kept("import os", UnsafeReason.IMPORT_NEVER_LAZY), _kept("from a import *", UnsafeReason.IMPORT_NEVER_LAZY)],
                id="star-import",
            ),
            pytest.param(
                "if TYPE_CHECKING:\n    from __future__ import annotations\n",
                [_kept("from __future__ import annotations", UnsafeReason.IMPORT_NEVER_LAZY)],
                id="future-import",
            ),
            pytest.param(
                "X = None\nif TYPE_CHECKING:\n    from a import X\n",
                [_kept("from a import X", UnsafeReason.NAME_ALREADY_BOUND)],
                id="name-bound-before",
            ),
        ],
    )
    def test_records_each_import_of_a_block(self, mocker: MockerFixture, source: str, outcomes: list[Outcome]) -> None:
        """Each import statement in a block has an outcome, with the reason that its block stays if it does."""
        recipe = create_recipe(mocker, source)
        recipe.run()
        assert_that(recipe.outcomes, equal_to(outcomes))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("", id="empty"),
            pytest.param('"""Shapes."""\n', id="only-a-docstring"),
            pytest.param("import os\n", id="no-block"),
            pytest.param("if TYPE_CHECKING:\n    X = int\n", id="block-without-imports"),
            pytest.param("if TYPE_CHECKING:\n    if condition:\n        import os\n", id="import-nested-in-the-block"),
            pytest.param("def f():\n    if TYPE_CHECKING:\n        import os\n", id="in-function"),
        ],
    )
    def test_records_nothing_without_an_import_directly_in_a_module_level_block(self, mocker: MockerFixture, source: str) -> None:
        """Other code, an import inside another statement of a block, and an import in a block inside a function have no outcome."""
        recipe = create_recipe(mocker, source)
        recipe.run()
        assert_that(recipe.outcomes, empty())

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
        file.touch()
        cleanup = RuffCleanup(tmp_path, [file], (3, 15))
        file.write_text(converted)
        cleanup.format([file])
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
        """A block in a file that starts with a UTF-8 byte order mark stays."""
        source = f"\ufeff{before}if TYPE_CHECKING:\n    import os\n"
        file = tmp_path / "x.py"
        file.write_text(source)
        recipe = TypeCheckingToLazy(file)
        recipe.run()
        assert_that(file.read_text(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([_kept("import os", UnsafeReason.FILE_HAS_BYTE_ORDER_MARK)]))
