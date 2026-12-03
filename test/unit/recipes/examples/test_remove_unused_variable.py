# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the example of removing unused variables."""

import pytest
from hamcrest import assert_that, is_

from renaissance.recipes.examples.remove_unused_variable import (
    remove_unused_variable_low_level,
    remove_unused_variable_using_refactor_method,
)
from test.unit.shared.factories import Factories
lazy from renaissance.core.model import ASTNode


# add a testcase for remove unused variable
class TestRemoveUnusedVariable:
    """AI: Tests the remove-unused-variable refactor examples produce the expected rewritten code."""

    @pytest.mark.parametrize(("_", "node_type"), Factories.node_types)
    def test_remove_unused_variable_using_refactor_method(self, _: str, node_type: type[ASTNode]) -> None:
        """AI: Verify remove_unused_variable_using_refactor_method produces the expected rewritten result."""
        result, expected = remove_unused_variable_using_refactor_method(node_type)
        assert_that(result, is_(expected))

    @pytest.mark.parametrize(("_", "node_type"), Factories.node_types)
    def test_remove_unused_variable_low_level(self, _: str, node_type: type[ASTNode]) -> None:
        """AI: Verify remove_unused_variable_low_level produces the expected rewritten result."""
        result, expected_result = remove_unused_variable_low_level(node_type)
        assert_that(result, is_(expected_result))
