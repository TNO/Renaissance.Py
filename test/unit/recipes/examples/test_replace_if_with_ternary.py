# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the example of replacing an if-else by a conditional expression."""

from hamcrest import assert_that, is_

from renaissance.recipes.examples.replace_if_with_ternary import replace_if_with_ternary


class TestReplaceIfWithTernaryOperator:
    """AI: Tests the replace-if-with-ternary refactor example produces the expected rewritten code."""

    def test_replace_if_with_ternary(self) -> None:
        """AI: Verify the replace-if-with-ternary refactor example produces the expected rewritten C source."""
        result = replace_if_with_ternary()

        expected_result_ternary = (
            "int a = 1;\n"
            "        int b = 2;\n"
            "        int c = 3;\n"
            "        int d = 4;\n"
            "        void f(){\n"
            "            c++; b=(a==1) ? 2:3; d++;\n"
            "        }"
        )
        assert_that(result, is_(expected_result_ternary))
