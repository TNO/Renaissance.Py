# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests that tree-sitter LST nodes expose the expected NodeProtocol metadata."""

import tree_sitter_cpp
from hamcrest import assert_that, equal_to

from renaissance.integrations.tree_sitter.adapter import TreeSitterAdapter
from renaissance.syntax_tree.semantic_kind import SemanticKind
lazy from renaissance.integrations.tree_sitter.lst import LSTNode

SOURCE = "int f() { return 1; }\n"


def load(source: str) -> LSTNode:
    """Parse C++ source with tree-sitter and return the root node of its LST."""
    adapter = TreeSitterAdapter(tree_sitter_cpp)
    return adapter.to_lst(source, adapter.parse_code(source)).root


def test_tree_sitter_nodes_expose_protocol_metadata() -> None:
    """Assert a tree-sitter LST node exposes the expected parser_kind and semantic_kind."""
    root = load(SOURCE)

    assert_that(root.parser_kind, equal_to("translation_unit"))
    assert_that(root.semantic_kind, equal_to(SemanticKind.TRANSLATION_UNIT))
    assert_that(root.children[0].parser_kind, equal_to("function_definition"))
    assert_that(root.children[0].semantic_kind, equal_to(SemanticKind.FUNCTION))


def test_tree_sitter_kind_key_preserves_unknown_parser_identity() -> None:
    """Assert kind_key is the semantic kind of a mapped node and the parser kind of an unmapped one."""
    function = load(SOURCE).children[0]

    assert_that(function.kind_key, equal_to(SemanticKind.FUNCTION))
    assert_that(function.children[0].kind_key, equal_to("primitive_type"))
