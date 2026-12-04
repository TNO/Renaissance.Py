# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for resolving C/C++ AST node references."""

import tempfile

import pytest
from hamcrest import (
    assert_that,
    contains_exactly,
    contains_string,
    equal_to,
    greater_than,
    has_length,
    instance_of,
    is_,
    is_in,
    same_instance,
)
from more_itertools.more import first

from renaissance.integrations.clang import ClangASTNode
from renaissance.integrations.clang.predicates import is_clang_declaration_reference, is_clang_type_reference
from renaissance.syntax_tree import ASTNode, ASTShower
from renaissance.syntax_tree.ast_finder import find_nodes
from renaissance.syntax_tree.semantic_kind import SemanticKind
from test.c_cpp.factories import Factories


class TestASTReference:
    """AI: Tests resolving C/C++ AST node references."""

    @pytest.mark.parametrize(
        ("_", "factory", "code", "args"),
        Factories.extend(
            [
                ("class A{ public: A(int x); }; void f(){ A a(3);}", ...),
                ("class A{ public: A(int x); }; A::A(int x){} void f(){ A a(3);}", ...),
                ("int a(); void f(){ int x = a();}", ...),
                ("int a(); int a(){return 0;} void f(){ int x = a();}", ...),
                ("int a(){return 0;} void f(){ int x = a();}", ...),
            ],
        ),
    )
    def test_definition_declaration_references(self, _, factory, code, args) -> None:
        """AI: Verify a call/construct expression references its function definition/declaration and vice versa."""
        ast = factory.create_from_text(code, "test.cpp")
        with tempfile.TemporaryDirectory() as temp_dir:
            ASTShower.store_node(f"{temp_dir}/c0.txt", ast)
        call = first(
            find_nodes(
                ast,
                lambda node: node.semantic_kind is SemanticKind.CALL or node.parser_kind in {"CXXConstructExpr", "CXX_CONSTRUCT_EXPR"},
            ),
        )
        assert_that(call, instance_of(ASTNode))
        refs = call.references
        assert_that(refs, has_length(greater_than(0)))
        refs = [r for r in refs if r.node.semantic_kind is SemanticKind.FUNCTION]

        assert_that(refs, has_length(greater_than(0)))
        for ref in refs:
            ref_node = ref.node
            assert_that(ref_node.name.lower(), equal_to("a"))
            referenced_by = ref_node.referenced_by
            assert_that(referenced_by, has_length(greater_than(0)))  # clang python return 2 references, clang json 1
            # clang python has a crosse reference to call clang json to the DeclRefExpr child of the call
            assert_that(call.name in [r.node.name for r in referenced_by] or call.children[0].name in [r.node.name for r in referenced_by])
        declarations = list(n for n in find_nodes(ast, lambda node: node.semantic_kind is SemanticKind.FUNCTION) if n.name != "f")
        assert_that(declarations, has_length(greater_than(0)))

    @pytest.mark.parametrize(("_", "factory"), Factories.factories)
    def test_call_reference(self, _, factory) -> None:
        """AI: Verify a function call reference resolves to its declared function and back via referenced_by."""
        ast = factory.create_from_text("void f(){} void f1(){ f();}", "test.c")
        call = first(find_nodes(ast, is_clang_declaration_reference))
        assert_that(call, instance_of(ASTNode))
        refs = call.references
        assert_that(refs, has_length(equal_to(1)))
        ref = refs[0]
        ref_node = ref.node
        assert_that(ref_node.semantic_kind, same_instance(SemanticKind.FUNCTION))
        assert_that(ref_node.name, equal_to("f"))
        referenced_by = ref_node.referenced_by
        assert_that(referenced_by, has_length(greater_than(0)))  # clang python return 2 references, clang json 1
        assert_that(referenced_by[0].node.children[0].name, is_(call.name))

    # self.assertTrue(call in [r.node for r in referenced_by])

    @pytest.mark.parametrize(
        ("_", "factory", "code", "args"),
        Factories.extend(
            [
                ("const int a = 3; const int b = a;", ...),
                ("int a = 3; void f() {int b = a;}", ...),
                ("void f() {int a = 3; int b = a;}", ...),
                ("void f(int a) {int b = a;}", ...),
            ],
        ),
    )
    def test_var_reference(self, _, factory, code, args) -> None:
        """AI: Verify a variable-use reference resolves to its declaration/parameter and back via referenced_by."""
        ast = factory.create_from_text(code, "test.c")
        using = first(find_nodes(ast, is_clang_declaration_reference))
        assert_that(using, instance_of(ASTNode))
        refs = using.references
        assert_that(refs, has_length(equal_to(1)))
        ref = refs[0]
        ref_node = ref.node
        assert_that(ref_node.semantic_kind, is_in({SemanticKind.PARAMETER, SemanticKind.DECLARATION}))
        referenced_by = ref_node.referenced_by
        assert_that(referenced_by, has_length(greater_than(0)))  # clang python return 2 references, clang json 1
        assert_that(using.text, is_in([r.node.text for r in referenced_by]))

    @pytest.mark.parametrize(
        ("_", "factory", "code", "language"),
        Factories.extend(
            [
                ("typedef int a; a b;", "c"),
                ("typedef int a; a b;", "cpp"),
                ("typedef struct A_Struct {int x; int y;} a; a b;", "cpp"),
                # disable failing test
                # ('class A {}; A a={};','cpp'),
            ],
        ),
    )
    def test_type_reference(self, _, factory, code, language) -> None:
        """AI: Verify a type-use reference resolves to its class/typedef declaration and back via referenced_by."""
        ast = factory.create_from_text(code, "test." + language)
        # in clang python, there is a TYPE_REF below the VAR_DECL node whereas
        # in clang json the VarDecl node contains the reference
        # use show_node to understand the difference
        # ASTShower.show_node(ast)
        using = first((n for n in find_nodes(ast, is_clang_type_reference) if len(n.references) > 0), None)
        if not using:
            using = first(
                n
                for n in find_nodes(ast, lambda node: node.semantic_kind in {SemanticKind.PARAMETER, SemanticKind.DECLARATION})
                if len(n.references) > 0
            )
        assert_that(using, instance_of(ASTNode))
        refs = using.references
        assert_that(refs, has_length(equal_to(1)))
        ref = refs[0]
        ref_node = ref.node
        assert_that(ref_node.semantic_kind, is_in({SemanticKind.CLASS, SemanticKind.DECLARATION}))
        referenced_by = ref_node.referenced_by
        assert_that(referenced_by, has_length(greater_than(0)))  # clang python returns 2 references, clang json 1
        assert_that(using.text, is_in([r.node.text for r in referenced_by]))

    @pytest.mark.parametrize(
        ("_", "factory", "code", "language"),
        Factories.extend(
            [
                ("class A {}; class B: public A {};", "cpp"),
                ("class A {}; class B: private A {};", "cpp"),
                ("struct A {}; class B: public A {};", "cpp"),
                ("struct A {}; struct B: private A {};", "cpp"),
                ("namespace NS {struct A {}; class B: private A {};}", "cpp"),
            ],
        ),
    )
    def test_base_class_reference(self, _, factory, code, language) -> None:
        """AI: Verify a derived class references its base class declaration."""
        ast = factory.create_from_text(code, "test." + language)

        # in clang python, there is a TYPE_REF below the CLASS_DECL node whereas
        # in clang json there is a bases/base element
        # use show_node to understand the difference
        using = first(find_nodes(ast, is_clang_type_reference), None)
        if not using:
            using = first(n for n in find_nodes(ast, lambda node: node.semantic_kind is SemanticKind.CLASS) if n.name == "B")
        assert_that(using, instance_of(ASTNode))
        refs = using.references
        assert_that(refs, has_length(equal_to(1)))
        ref = refs[0]
        ref_node = ref.node
        assert_that(ref_node.semantic_kind, same_instance(SemanticKind.CLASS))
        referenced_by = ref_node.referenced_by
        assert_that(referenced_by, has_length(greater_than(0)))  # clang python return 2 references, clang json 1
        name = referenced_by[0].node.children[0].name if len(referenced_by[0].node.children) else referenced_by[0].node.name
        if isinstance(using, ClangASTNode):
            assert_that(name, is_in(using.name))
            for r in referenced_by:
                assert_that(r.node.signature, contains_string(using.signature))
        else:
            assert_that(name, is_(using.name))
            assert_that([r.node for r in referenced_by], contains_exactly(using))
