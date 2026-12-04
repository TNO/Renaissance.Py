# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the snake_case text utility."""

import pytest
from hamcrest import assert_that, equal_to

from renaissance.utils.text_utils import snake_case


class TestSnakeCase:
    """AI: Tests for the snake_case text utility."""

    @pytest.mark.parametrize(
        ("input_str", "expected"),
        [
            ("A", "a"),
            ("already_snake", "already_snake"),
            ("Base64Encode", "base64_encode"),
            ("CamelCase", "camel_case"),
            ("HTML5Parser", "html5_parser"),
            ("HTMLParser", "html_parser"),
            ("Python3Refactoring", "python3_refactoring"),
            ("PythonRefactoring", "python_refactoring"),
            ("SimplifyRenaissance", "simplify_renaissance"),
            ("TestSnakeCase", "test_snake_case"),
        ],
    )
    def test_snake_case(self, input_str, expected) -> None:
        """AI: Assert snake_case converts camelCase/PascalCase strings to snake_case, preserving acronyms."""
        assert_that(snake_case(input_str), equal_to(expected))
