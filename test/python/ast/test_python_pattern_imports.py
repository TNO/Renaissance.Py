# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for matching the imported names of an import statement with a placeholder."""

import pytest
from hamcrest import assert_that, equal_to, has_length

from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern

IMPORT_PATTERN = "import $$names"
FROM_IMPORT_PATTERN = "from $module import $$names"


def _find(pattern: str, code: str) -> list[PatternMatch]:
    """Return the matches of pattern in code, parsed with the RST backend."""
    factory = PythonFactory(PythonRstNode)
    root = factory.create_from_text(code, "demo.py")
    return list(match_pattern([root], PythonPatternFactory(factory).create_statements(pattern)))


class TestPatternImports:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("pattern", "placeholder", "code", "expected_names"),
        [
            pytest.param(IMPORT_PATTERN, "$$names", "import os\n", ["os"], id="one_name"),
            pytest.param(IMPORT_PATTERN, "$$names", "import numpy as np\n", ["numpy as np"], id="alias"),
            pytest.param(IMPORT_PATTERN, "$$names", "import os, sys, re\n", ["os", "sys", "re"], id="several_names"),
            pytest.param(
                FROM_IMPORT_PATTERN,
                "$$names",
                "from a import (\n    b,\n    c as d,\n)\n",
                ["b", "c as d"],
                id="parenthesized_from_import",
            ),
            pytest.param(
                "from unittest import TestCase, $$symbols",
                "$$symbols",
                "from unittest import TestCase\n",
                [],
                id="no_further_names",
            ),
        ],
    )
    def test_placeholder_captures_every_imported_name(self, pattern: str, placeholder: str, code: str, expected_names: list[str]) -> None:
        """Verify a `$$` placeholder matches the imported names, with or without `as`, and captures each as an AST node."""
        matches = _find(pattern, code)

        assert_that(matches, has_length(1))
        assert_that([name.signature for name in matches[0].expansions[placeholder]], equal_to(expected_names))

    @pytest.mark.parametrize(
        ("code", "expected_matches"),
        [
            pytest.param("import numpy as np\n", 1, id="same_alias"),
            pytest.param("import numpy as pd\n", 0, id="other_alias"),
            pytest.param("import numpy\n", 0, id="no_alias"),
        ],
    )
    def test_written_alias_must_be_the_same(self, code: str, expected_matches: int) -> None:
        """Verify an alias written in the pattern, as in `import $m as np`, matches only that alias."""
        assert_that(_find("import $m as np", code), has_length(expected_matches))
