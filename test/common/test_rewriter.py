# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the byte-level content Rewriter."""

import pytest
from hamcrest import assert_that, equal_to

from renaissance.common.rewriter import Rewriter


class TestRewriter:
    """AI: Tests for the byte-level content Rewriter."""

    @pytest.mark.parametrize(
        ("initial_bytes", "start", "end", "new_content", "expected_bytes"),
        [
            (b"abcdefghij", 5, 10, b"hellooo", b"abcdehellooo"),
            (b"abcdefghij", 5, 10, b" world", b"abcde world"),
            (b"abcdefghij", 0, 0, b"BEGIN", b"BEGINabcdefghij"),
            (b"abcdefghij", 2, 4, b"XY", b"abXYefghij"),
            (b"abcdefghij", 0, 10, b"REPLACED", b"REPLACED"),
            (b"abcdefghij", -1, -1, b"AT_END", b"abcdefghijAT_END"),
            (b"abcdefghij", 5, -1, b"AT_END", b"abcdeAT_END"),
        ],
    )
    def test_replace(self, initial_bytes, start, end, new_content, expected_bytes) -> None:
        """AI: Assert Rewriter.replace produces the expected byte sequence after a single replacement."""
        rewriter = Rewriter(initial_bytes)
        rewriter.replace(start, end, new_content)
        result = rewriter.apply()
        assert_that(expected_bytes, equal_to(result))

    def test_multiple_replaces(self) -> None:
        """AI: Assert Rewriter correctly applies several overlapping and non-overlapping replacements together."""
        initial_bytes = b"abcdefghij"
        rewriter = Rewriter(initial_bytes)
        rewriter.replace(5, 10, b"hello")
        rewriter.replace(5, 10, b" world")
        rewriter.replace(0, 0, b"BEGIN")
        result = rewriter.apply()
        assert_that(result, equal_to(b"BEGINabcdehello world"))
