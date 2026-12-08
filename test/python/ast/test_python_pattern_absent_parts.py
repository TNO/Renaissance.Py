# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests that a `$x` placeholder for an optional part of a statement matches only code that has that part."""

import pytest
from hamcrest import assert_that, has_length

from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern

IMPORT_AS = "import $m as $alias"
EXCEPT_AS = "try:\n    pass\nexcept $e as $n:\n    pass"
NAMED_KEYWORD = "f($kw=$v)"
MAPPING_REST = "match v:\n    case {**$r}:\n        pass"


def _find(pattern: str, code: str) -> list[PatternMatch]:
    """Return the matches of pattern in code, parsed with the RST backend."""
    factory = PythonFactory(PythonRstNode)
    root = factory.create_from_text(code, "demo.py")
    return list(match_pattern([root], PythonPatternFactory(factory).create_statements(pattern)))


class TestPatternAbsentParts:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("pattern", "code", "expected_matches"),
        [
            pytest.param(IMPORT_AS, "import numpy as np\n", 1, id="import_with_alias"),
            pytest.param(IMPORT_AS, "import os\n", 0, id="import_without_alias"),
            pytest.param(EXCEPT_AS, "try:\n    pass\nexcept E as n:\n    pass\n", 1, id="except_with_name"),
            pytest.param(EXCEPT_AS, "try:\n    pass\nexcept E:\n    pass\n", 0, id="except_without_name"),
            pytest.param(NAMED_KEYWORD, "f(a=1)\n", 1, id="named_keyword"),
            pytest.param(NAMED_KEYWORD, "f(**d)\n", 0, id="unpacked_keyword"),
            pytest.param(MAPPING_REST, "match v:\n    case {**rest}:\n        pass\n", 1, id="mapping_with_rest"),
            pytest.param(MAPPING_REST, "match v:\n    case {}:\n        pass\n", 0, id="mapping_without_rest"),
        ],
    )
    def test_placeholder_matches_only_a_present_part(self, pattern: str, code: str, expected_matches: int) -> None:
        """Verify a `$x` placeholder for an optional part matches code with that part and not code without it."""
        assert_that(_find(pattern, code), has_length(expected_matches))
