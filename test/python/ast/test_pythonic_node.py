# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the Pythonic RST AST node wrapper."""

import ast

from hamcrest import assert_that, equal_to, not_none, same_instance

from renaissance.integrations.python.ast.rst_node import PythonRstNode


class TestPythonicNode:
    """AI: Tests for the Pythonic RST AST node wrapper."""

    def test_it_can_be_created(self) -> None:
        """AI: Verify a PythonRstNode can be created from a bare ast.Pass node."""
        it = PythonRstNode(ast.Pass())
        assert_that(it, not_none())
        # TODO(pjljvandelaar): Wrong test - A constructor never returns None
        #  https://github.com/TNO/Renaissance.Py/issues/438

    def test_it_has_elements(self) -> None:
        """AI: Verify indexing a PythonRstNode returns the same element as its children property."""
        it = PythonRstNode(ast.parse("def fun():  pass"))
        assert_that(it[0], same_instance(it.children[0]))

    def test_it_has_multiple_elements(self) -> None:
        """AI: Verify slicing a PythonRstNode returns the same slice as its children property."""
        it = PythonRstNode(ast.parse("def fun():  pass"))
        it = PythonRstNode(ast.parse("0\n1\n2\n3\n4\n5\n6\n7\n8\n9\n"))
        assert_that(it[1:3], equal_to(it.children[1:3]))
