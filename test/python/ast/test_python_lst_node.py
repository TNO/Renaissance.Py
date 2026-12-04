# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the LST-based Python AST node implementation."""

import warnings

import hypothesis
import hypothesmith
import libcst
import pytest
from hamcrest import assert_that, equal_to, is_in, is_not, not_, same_instance
from hypothesis import HealthCheck, given, settings
lazy import tree_sitter
lazy import tree_sitter_python

from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.tree_sitter.lst import LSTNode
from renaissance.syntax_tree.semantic_kind import SemanticKind
from utils_for_tests import reject_unsupported_code

TREE_SITTER_PYTHON = tree_sitter.Parser(tree_sitter.Language(tree_sitter_python.language()))


def reject_code_tree_sitter_cannot_parse(code: str) -> None:
    """Reject valid Python that tree-sitter-python cannot parse, with a warning, as that is a bug of tree-sitter-python."""
    if TREE_SITTER_PYTHON.parse(code.encode()).root_node.has_error:
        warnings.warn(
            f"tree-sitter-python cannot parse this valid Python, so the example is skipped: {code!r}. "
            "Report it at https://github.com/tree-sitter/tree-sitter-python/issues, unless it is already reported there; "
            "see https://github.com/TNO/Renaissance.Py/issues/367.",
            stacklevel=2,
        )
        hypothesis.reject()


class TestPythonLstNode:
    """AI: Tests for the LST-based Python AST node implementation."""

    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        """AI: Build the LST-backed Python factory and pattern factory used by the LST node tests."""
        self.factory = PythonFactory(LSTNode)
        self.pattern_factory = PythonPatternFactory(self.factory)

    def test_stmt_kind(self) -> None:
        """AI: Verify two equivalent statements differing only in whitespace produce equal LST nodes."""
        src = self.factory.create_from_text("x =1")
        target = self.factory.create_from_text("x   =  1")
        assert_that(src, not_(same_instance(target)))
        assert_that(src, equal_to(target))

    @pytest.mark.hypothesisslow
    @given(code=hypothesmith.from_node(libcst.BaseStatement))
    @settings(max_examples=250, suppress_health_check=list(HealthCheck))
    def test_from_cst_returns_statement(self, code: str) -> None:
        """AI: Verify creating a node from arbitrary hypothesis-generated CST code yields a non-NODE-kind child."""
        reject_unsupported_code(code)
        reject_code_tree_sitter_cannot_parse(code)
        factory = PythonFactory(LSTNode)
        node = factory.create_from_text(code)
        print(f"testing {code=} with LSTNode")
        assert_that(node.children[0].semantic_kind, is_not(same_instance(SemanticKind.NODE)), f"{code=}")

    @pytest.mark.xfail(
        reason="LSTNode.__hash__ is derived from self.children, which add_child() mutates after "
        "construction - mutating a node already stored in a set corrupts its hash bucket, so "
        "membership checks silently fail even though the object is still the set's only member.",
        strict=True,
    )
    def test_hash_stays_stable_after_add_child(self) -> None:
        """AI: Document that LSTNode.__hash__ becomes unstable after add_child mutates the node's children."""
        parent = LSTNode("block", {}, "block text")
        child = LSTNode("stmt", {"name": "a"}, "a;")
        nodes = {parent}
        parent.add_child(child)
        assert_that(parent, is_in(nodes))
