# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests that the native ast-based Python node exposes the expected NodeProtocol metadata."""

import ast

import pytest
from hamcrest import assert_that, equal_to, has_item, has_property

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.ast_finder import find_nodes
from renaissance.syntax_tree.ast_rewriter import Rewritable
from renaissance.syntax_tree.semantic_kind import SemanticKind


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
@pytest.mark.parametrize(
    ("code", "semantic_kind"),
    [
        pytest.param("a and b", SemanticKind.BINARY_OPERATION, id="boolean-operation"),
        pytest.param("a < b", SemanticKind.BINARY_OPERATION, id="comparison"),
        pytest.param("1j", SemanticKind.LITERAL, id="imaginary-number"),
        pytest.param("'a' 'b'", SemanticKind.LITERAL, id="concatenated-string"),
        pytest.param("del a", SemanticKind.STATEMENT, id="del"),
        pytest.param("lazy import a", SemanticKind.IMPORT, id="lazy-import"),
        pytest.param("lazy from a import b", SemanticKind.IMPORT, id="lazy-from-import"),
    ],
)
def test_backends_give_code_the_same_semantic_kind(
    node_type: type[PythonRstNode | PythonCstNode], code: str, semantic_kind: SemanticKind
) -> None:
    """The node for the whole code has the same semantic kind on both backends."""
    nodes = find_nodes(node_type.load_from_text(code), lambda node: node.signature.strip() == code)
    assert_that([node.semantic_kind for node in nodes], has_item(semantic_kind))


STATEMENTS_ON_ONE_LINE = "x = 1; y = 2\nimport a\n"


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
def test_each_statement_of_a_module_is_its_child(node_type: type[PythonRstNode | PythonCstNode]) -> None:
    """Each statement, also one after a semicolon, is a child of the module with the semantic kind of the statement."""
    module = node_type.load_from_text(STATEMENTS_ON_ONE_LINE)
    assert_that(
        [child.semantic_kind for child in module.children],
        equal_to([SemanticKind.ASSIGNMENT, SemanticKind.ASSIGNMENT, SemanticKind.IMPORT]),
    )


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
@pytest.mark.parametrize(
    "statement",
    [
        pytest.param("if a:\n        b", id="indented-body"),
        pytest.param("@d\n    def f():\n        b", id="decorated-function"),
        pytest.param("x = 'é'", id="non-ascii"),
    ],
)
def test_the_signature_of_a_nested_statement_is_its_source_text(node_type: type[PythonRstNode | PythonCstNode], statement: str) -> None:
    """The signature of a statement in a body keeps its indentation and has no comment line above it or line end after it."""
    module = node_type.load_from_text(f"if x:\n    # c\n    {statement}\n")
    body = next(child for child in module.children[0].children if child.parser_kind in {"BaseSuite", "ImplicitNode"})
    assert_that([child.signature for child in body.children], equal_to([statement]))


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
def test_comments_at_the_start_and_end_of_a_module_are_no_children(node_type: type[PythonRstNode | PythonCstNode]) -> None:
    """A module with comment lines and a blank line before and after its statement has only the statement as child."""
    module = node_type.load_from_text("# start\n\nx = 1\n# end\n")
    assert_that([child.signature for child in module.children], equal_to(["x = 1"]))


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
def test_comments_at_the_start_and_end_of_a_body_are_no_children(node_type: type[PythonRstNode | PythonCstNode]) -> None:
    """A body with a comment after the colon and a comment line at its end has only its statement as child."""
    if_statement = node_type.load_from_text("if x:  # start\n    a\n    # end\n").children[0]
    body = next(child for child in if_statement.children if child.parser_kind in {"BaseSuite", "ImplicitNode"})
    assert_that([child.signature for child in body.children], equal_to(["a"]))


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
def test_the_next_sibling_of_a_statement_is_the_next_statement(node_type: type[PythonRstNode | PythonCstNode]) -> None:
    """The next sibling of a statement is the statement after it, also when a comment line is between them."""
    module = node_type.load_from_text("x = 1  # c\n# d\ny = 2\n")
    assert_that(module.children[0].next_sibling, has_property("signature", "y = 2"))


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
def test_the_code_of_a_statement_ends_before_its_semicolon(node_type: type[PythonRstNode | PythonCstNode]) -> None:
    """The signature of each statement of a module is its own code, without the semicolon after it."""
    module = node_type.load_from_text(STATEMENTS_ON_ONE_LINE)
    assert_that([child.signature for child in module.children], equal_to(["x = 1", "y = 2", "import a"]))


def test_python_nodes_satisfy_rewritable() -> None:
    """AI: Assert Python CST and RST nodes satisfy Rewritable; the annotations also gate this statically."""
    cst: Rewritable = PythonCstNode.load_from_text("f(1)")
    rst: Rewritable = PythonRstNode.load_from_text("f(1)")

    assert isinstance(cst, Rewritable)
    assert isinstance(rst, Rewritable)


def test_native_ast_exposes_protocol_metadata() -> None:
    """AI: Assert a native ast-based Python node exposes the expected parser_kind and semantic_kind."""
    node = PythonFactory(ast.AST).create_from_text("def f(): pass").body[0]

    assert node.parser_kind == "FunctionDef"
    assert node.semantic_kind is SemanticKind.FUNCTION


def test_python_cst_exposes_protocol_metadata() -> None:
    """AI: Assert a Python CST node exposes the expected parser_kind and semantic_kind."""
    root = PythonCstNode.load_from_text("def f(): pass")

    assert root.parser_kind == "Module"
    assert root.semantic_kind is SemanticKind.TRANSLATION_UNIT
    assert root.children[0].semantic_kind is SemanticKind.FUNCTION


def test_python_rst_exposes_protocol_metadata() -> None:
    """AI: Assert a Python RST node exposes the expected parser_kind and semantic_kind."""
    root = PythonRstNode.load_from_text("f(1)")

    assert root.parser_kind == "Module"
    assert root.semantic_kind is SemanticKind.TRANSLATION_UNIT


def test_python_rst_kind_key_preserves_unknown_parser_identity() -> None:
    """AI: Assert kind_key falls back to the parser kind for an RST node with no mapped semantic kind."""
    node_type = "NotARealNode"
    node = type(node_type, (), {"_fields": []})()
    root = PythonRstNode(node)

    assert root.kind_key == node_type
