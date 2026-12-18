# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the tree-sitter LSTNode: its byte offsets and its hash."""

import sys

import pytest
import tree_sitter_cpp
from hamcrest import assert_that, equal_to, is_in

from renaissance.integrations.tree_sitter.adapter import TreeSitterAdapter
from renaissance.integrations.tree_sitter.lst import LSTNode
from renaissance.syntax_tree.ast_rewriter import ASTRewriter

ASCII_SOURCE = 'const char* x = "abc";\nint y = f(1);\n'
# Each 'e-acute' is one character but two UTF-8 bytes, so character and byte offsets diverge after it.
NON_ASCII_SOURCE = 'const char* x = "ééé";\nint y = f(1);\n'

ENCODING_BUG = pytest.mark.xfail(
    reason="LSTNode.offset is a byte offset from tree-sitter, but length is len(signature) in characters "
    "and the signature itself is cut out of the source with byte offsets applied to str, so both "
    "the span and the text slip by one per extra UTF-8 byte.",
    strict=True,
)


def load(source: str) -> LSTNode:
    """Parse C++ source with tree-sitter and return the root node of its LST."""
    adapter = TreeSitterAdapter(tree_sitter_cpp)
    return adapter.to_lst(source, adapter.parse_code(source)).root


@pytest.mark.parametrize(
    "source",
    [
        pytest.param(ASCII_SOURCE, id="ascii"),
        pytest.param(NON_ASCII_SOURCE, id="non_ascii", marks=ENCODING_BUG),
    ],
)
def test_offsets_address_the_bytes_of_the_node_text(source: str) -> None:
    """Assert the rewriter's byte slice at a statement's offsets is the statement's own text."""
    root = load(source)
    statement = root.children[0]
    content = root.text.encode(sys.getfilesystemencoding())
    start = statement.offset - root.offset
    end = statement.end_offset - root.offset

    assert_that(content[start:end], equal_to(statement.text.encode(sys.getfilesystemencoding())))


@ENCODING_BUG
def test_rewrite_preserves_non_ascii_text_outside_the_replaced_node() -> None:
    """Assert replacing the last statement leaves the preceding non-ASCII line intact."""
    root = load(NON_ASCII_SOURCE)
    rewriter = ASTRewriter(root)
    rewriter.replace("int y = g(2);", root.children[-1])

    assert_that(rewriter.apply_to_string(), equal_to('const char* x = "ééé";\nint y = g(2);\n'))


@pytest.mark.xfail(
    reason="LSTNode.__hash__ is derived from self.children, which add_child() mutates after "
    "construction - mutating a node already stored in a set corrupts its hash bucket, so "
    "membership checks silently fail even though the object is still the set's only member.",
    strict=True,
)
def test_hash_stays_stable_after_add_child() -> None:
    """Assert a node stays findable in a set after add_child mutates its children."""
    parent = LSTNode("block", {}, "block text")
    child = LSTNode("stmt", {"name": "a"}, "a;")
    nodes = {parent}
    parent.add_child(child)
    assert_that(parent, is_in(nodes))
