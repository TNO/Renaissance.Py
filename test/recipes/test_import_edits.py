# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the edits that add an import to a module."""

lazy from pathlib import Path

import pytest
from hamcrest import assert_that, equal_to

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.import_edits import add_future_annotations, add_type_checking_import
from renaissance.recipes.python_refactoring import PythonRefactoring

SELF_IMPORT = "from typing import Self"
NEW_BLOCK = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from typing import Self\n"


def _recipe(source: str, directory: Path) -> PythonRefactoring[PythonCstNode]:
    """Return a recipe that edits source in memory."""
    file = directory / "shapes.py"
    file.write_text(source)
    recipe = PythonRefactoring(file, PythonCstNode)
    recipe.in_memory = True
    return recipe


class TestAddFutureAnnotations:
    """Tests for add_future_annotations."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("import math\n", "from __future__ import annotations\n\nimport math\n", id="import"),
            pytest.param("# Shapes.\n\nx = 1\n", "# Shapes.\n\nfrom __future__ import annotations\n\nx = 1\n", id="comment"),
            pytest.param('"""Shapes."""\n\nx = 1\n', '"""Shapes."""\n\nfrom __future__ import annotations\n\nx = 1\n', id="docstring"),
            pytest.param("x\n", "from __future__ import annotations\n\nx\n", id="name"),
            pytest.param('b"Shapes."\n\nx = 1\n', 'from __future__ import annotations\n\nb"Shapes."\n\nx = 1\n', id="bytes"),
            pytest.param(
                "from __future__ import division\n\nx = 1\n",
                "from __future__ import annotations\n\nfrom __future__ import division\n\nx = 1\n",
                id="other-future-import",
            ),
        ],
    )
    def test_adds_the_import_first(self, tmp_path: Path, source: str, expected: str) -> None:
        """The import becomes the first statement, after a docstring and the comments above the code."""
        recipe = _recipe(source, tmp_path)
        add_future_annotations(recipe)
        assert_that(recipe.apply_to_string(), equal_to(expected))

    @pytest.mark.parametrize("names", ["annotations", "division, annotations"])
    def test_keeps_an_existing_import(self, tmp_path: Path, names: str) -> None:
        """A module that already imports annotations from `__future__` stays as it is."""
        source = f"from __future__ import {names}\n\nx = 1\n"
        recipe = _recipe(source, tmp_path)
        add_future_annotations(recipe)
        assert_that(recipe.apply_to_string(), equal_to(source))


class TestAddTypeCheckingImport:
    """Tests for add_type_checking_import."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(
                "if TYPE_CHECKING:\n    import math\n\nx = 1\n",
                "if TYPE_CHECKING:\n    import math\n    from typing import Self\n\nx = 1\n",
                id="block",
            ),
            pytest.param(
                "if typing.TYPE_CHECKING:\n    import math\n",
                "if typing.TYPE_CHECKING:\n    import math\n    from typing import Self\n",
                id="block-with-a-dot",
            ),
            pytest.param(
                "if TYPE_CHECKING:  # pragma: no cover\n    import math  # for pi\n",
                "if TYPE_CHECKING:  # pragma: no cover\n    import math  # for pi\n    from typing import Self\n",
                id="block-with-comments",
            ),
        ],
    )
    def test_extends_an_existing_block(self, tmp_path: Path, source: str, expected: str) -> None:
        """The import goes after the last statement of the first `if TYPE_CHECKING:` block, and the comments stay."""
        recipe = _recipe(source, tmp_path)
        add_type_checking_import(recipe, SELF_IMPORT)
        assert_that(recipe.apply_to_string(), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("x = 1\n", f"{NEW_BLOCK}\nx = 1\n", id="no-imports"),
            pytest.param('"""Shapes."""\n\nx = 1\n', f'"""Shapes."""\n\n{NEW_BLOCK}\nx = 1\n', id="docstring"),
            pytest.param("import math  # for pi\n\nx = 1\n", f"import math  # for pi\n{NEW_BLOCK}\nx = 1\n", id="import"),
            pytest.param(
                "import math\nimport os\n\nx = 1\n\nimport sys\n",
                f"import math\nimport os\n{NEW_BLOCK}\nx = 1\n\nimport sys\n",
                id="two-groups-of-imports",
            ),
            pytest.param(
                "from typing import TYPE_CHECKING, Any\n\nx = 1\n",
                "from typing import TYPE_CHECKING, Any\n\nif TYPE_CHECKING:\n    from typing import Self\n\nx = 1\n",
                id="type-checking-imported",
            ),
            pytest.param(
                "import math\n\nif False:\n    import os\n",
                f"import math\n{NEW_BLOCK}\nif False:\n    import os\n",
                id="if-false",
            ),
            pytest.param(
                "import math\n\nif TYPE_CHECKING: import os\n",
                f"import math\n{NEW_BLOCK}\nif TYPE_CHECKING: import os\n",
                id="block-on-one-line",
            ),
            pytest.param(
                "import math\n\nif (\n    TYPE_CHECKING\n): import os\n",
                f"import math\n{NEW_BLOCK}\nif (\n    TYPE_CHECKING\n): import os\n",
                id="block-on-the-last-line-of-the-condition",
            ),
        ],
    )
    def test_adds_a_block(self, tmp_path: Path, source: str, expected: str) -> None:
        """Without a block to extend, a new one goes after the first group of imports, or before the first statement.

        A missing import of `TYPE_CHECKING` is added too. An `if False:` block and a block on one line are not extended.
        """
        recipe = _recipe(source, tmp_path)
        add_type_checking_import(recipe, SELF_IMPORT)
        assert_that(recipe.apply_to_string(), equal_to(expected))

    def test_follows_the_future_import(self, tmp_path: Path) -> None:
        """Added after add_future_annotations in a module without imports, the block comes second."""
        recipe = _recipe("x = 1\n", tmp_path)
        add_future_annotations(recipe)
        add_type_checking_import(recipe, SELF_IMPORT)
        assert_that(recipe.apply_to_string(), equal_to(f"from __future__ import annotations\n\n{NEW_BLOCK}\nx = 1\n"))
