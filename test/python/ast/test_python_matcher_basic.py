# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests documenting basic code-to-code matching for the Python pattern matcher."""

from typing import ClassVar
lazy from collections.abc import Sequence

import pytest

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from utils.util_equivalence_classes import assert_pair_equivalence, make_parametersets_of_equivalence_classes
lazy from renaissance.syntax_tree.node_protocol import NodeProtocol


class TestPythonMatcherBasic:
    """Test Class for basic match functionality.

    This test class documents how we want to match "code with code" in Python.

    The test class high-lights the insensitivity of code to comments and white spaces.
    """

    TRIVIA_CLASSES: ClassVar[list[list[str]]] = [
        [
            "x = 1",
            "x = 1  # This is a comment",  # with comment
            "x  =  1  ",  # with extra spaces
            "x\t=\t1\t",  # with tabs
            "# This is a comment\nx    =    1   \n# This is a comment   ",  # multi line - mixed
            #    " x = 1",  # start with extra space
        ],
        # single if statement containing multiple statements
        [
            "if c: pass;pass",  # with semicolon as statement separator
            "if c:\n    pass\n    pass",
        ],
        # multiple statements, first statement is if statement
        [
            "if c: pass\npass",
            "if c:\n    pass\npass",
        ],
    ]

    # generate test cases from equivalence classes
    PATTERN_FACTORY: ClassVar[PythonPatternFactory] = PythonPatternFactory(PythonFactory(PythonRstNode))
    CST_PATTERN_FACTORY: ClassVar[PythonPatternFactory] = PythonPatternFactory(PythonFactory(PythonCstNode))

    # a and b have the same type as the return type of PATTERN_FACTORY.create_statements,
    # which is Sequence[NodeProtocol]
    @pytest.mark.parametrize(
        ("a", "b", "expected"),
        make_parametersets_of_equivalence_classes("trivia", PATTERN_FACTORY.create_statements, TRIVIA_CLASSES)
        + make_parametersets_of_equivalence_classes("cst trivia", CST_PATTERN_FACTORY.create_statements, TRIVIA_CLASSES),
    )
    def test_pairs_of_equivalence_classes(self, a: Sequence[NodeProtocol], b: Sequence[NodeProtocol], *, expected: bool) -> None:
        """AI: Verify code snippet pairs differing only in comments/whitespace match as expected."""
        assert_pair_equivalence(a, b, expected)
