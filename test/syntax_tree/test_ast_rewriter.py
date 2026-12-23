# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the ASTRewriter."""

import sys
lazy from collections.abc import Callable, Sequence

import pytest
from hamcrest import assert_that, equal_to, has_length, same_instance
lazy from pytest_mock import MockerFixture

from c_cpp.factories import Factories
from renaissance.integrations.clang import ClangASTNode, CPatternFactory
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree import ASTFactory, ASTRewriter, PatternMatch
from renaissance.syntax_tree.ast_rewriter import Rewritable, _RewriteAction, _RewriteActions
from renaissance.syntax_tree.match_finder import find_all, match_pattern
from renaissance.utils.ast_utils import traverse
from utils_for_tests import compress, debug_print

ATTRIBUTE = "x.y\n"
ATTRIBUTE_PATTERN = "$o.$a"


class TestCommentLocation:
    """AI: Tests locating the trailing comment adjacent to a code range."""

    @pytest.mark.parametrize(
        ("_", "start_offset", "stop_offset", "content", "expected"),
        [
            (
                "single_line_comment",
                0,
                50,
                b"Some code // this is a comment\nMore code",
                (10, 30),
            ),
            (
                "double_line_comment",
                0,
                50,
                b"Some code// one\n // two\nMore code",
                (17, 23),
            ),
            (
                "block_comment",
                0,
                50,
                b"Some code /* this is a block comment */ More code",
                (10, 39),
            ),
            (
                "hash_comment",
                0,
                50,
                b"Some code # this is a hash comment\nMore code",
                (10, 34),
            ),
            ("no_comment", 0, 50, b"Some code with no comment\nMore code", (-1, -1)),
            (
                "comment_outside_range",
                0,
                10,
                b"Some code // this is a comment\nMore code",
                (-1, -1),
            ),
            (
                "multiple_comments",
                0,
                50,
                b"Some code // first comment\nMore code /* second comment */",
                (10, 26),
            ),
            pytest.param(
                "multiline_hash_comment",
                0,
                50,
                b"Some code\n# first\n# second\nMore code",
                (10, 26),
                marks=pytest.mark.xfail(
                    reason="get_comment_location only finds the single closest # line via rfind - "
                    "a multi-line contiguous comment block is truncated to its last line.",
                    strict=True,
                ),
            ),
            pytest.param(
                "multiline_slash_comment",
                0,
                50,
                b"Some code\n// first\n// second\nMore code",
                (10, 28),
                marks=pytest.mark.xfail(
                    reason="Same single-line limitation as multiline_hash_comment, for the // branch.",
                    strict=True,
                ),
            ),
        ],
    )
    def test(
        self,
        _,
        start_offset: int,
        stop_offset: int,
        content: bytes,
        expected: tuple[int, int],
    ) -> None:
        """Verify get_comment_location finds the expected comment span for each comment-style scenario."""
        result = _RewriteActions.get_comment_location(start_offset, stop_offset, content)
        assert_that(expected, equal_to(result))


class TestRewrites:
    """AI: Base class with shared helpers for ASTRewriter rewrite-action tests."""

    def test_passing_case_in_clang(self) -> None:
        """AI: Verify insert_before places replacement text between two adjacent comments in a C declaration."""
        # action: Callable[[ASTRewriter, str, Sequence[ASTNode], bool, bool], None],
        # factory: ASTFactory,code: str, replacement: str, include_whitespace: bool, include_comments: bool, expected: str):
        factory = ASTFactory(ClangASTNode, [])
        atu = factory.create_from_text("void f() { /* c1 */ /* c2 */ int a=3;\n}", "test.cpp")
        pattern_factory = CPatternFactory(factory)
        declaration_pattern = pattern_factory.create_declarations("int a=3;")
        found = match_pattern(atu.children, declaration_pattern)

        rewriter = ASTRewriter(atu)
        for match in found:  # .map(lambda m: m.nodes).to_iterable():
            nodes = match.nodes
            rewriter.insert_before("int b=4;int c=5;", nodes, True, True)
        assert_that(
            rewriter.apply_to_string(),
            equal_to("void f() { /* c1 */ int b=4;int c=5;\n /* c2 */ int a=3;\n}"),
        )

    @staticmethod
    def do_test(
        action: Callable[[ASTRewriter, str, Sequence[Rewritable], bool, bool], None],
        factory: ASTFactory,
        code: str,
        replacement: str,
        include_whitespace: bool,
        include_comments: bool,
        expected: str,
    ) -> None:
        """AI: Apply the given rewrite action to the matched declaration and assert the resulting text matches expected."""
        atu = factory.create_from_text(code, "test.cpp")
        pattern_factory = CPatternFactory(factory)
        declaration_pattern = pattern_factory.create_declarations("int a=3;")
        rewriter = ASTRewriter(atu)
        found = match_pattern(atu.children, declaration_pattern)

        for match in found:  # .map(lambda m: m.nodes).to_iterable():
            nodes: Sequence[Rewritable] = match.nodes
            action(rewriter, replacement, nodes, include_whitespace, include_comments)
        expected_result = factory.create_from_text(expected, "test.cpp")
        actual = rewriter.apply_to_string()
        actual_result = factory.create_from_text(rewriter.apply_to_string(), "test.cpp")
        debug_print(
            actual,
            actual_result,
            atu,
            code,
            expected,
            expected_result,
            include_comments,
            include_whitespace,
        )

        assert_that(actual, equal_to(expected))


class TestRemove(TestRewrites):
    """AI: Tests for ASTRewriter.remove."""

    @pytest.mark.parametrize(
        ("name", "factory", "code", "include_whitespace", "include_comments", "expected"),
        list(
            Factories.extend(
                [
                    ("void f() { /* c1 */ int a=3;\n}", True, True, "void f() {\n}"),
                    (
                        "void f() { int x=2; //x cmt\n  int a=3;\n}",
                        True,
                        True,
                        "void f() { int x=2; //x cmt\n}",
                    ),
                ],
            ),
        ),
    )
    def test(
        self,
        name: str,
        factory: ASTFactory,
        code: str,
        *,
        include_whitespace: bool,
        include_comments: bool,
        expected: str,
    ) -> None:
        """AI: Apply ASTRewriter.remove to the matched declaration and assert the resulting text matches expected."""
        self.do_test(
            # remove takes no replacement text, so the action signature's second parameter is dropped here.
            lambda rewriter, _, nodes, whitespace, comments: ASTRewriter.remove(rewriter, nodes, whitespace, comments),
            factory,
            code,
            "int aa=4;",
            include_whitespace,
            include_comments,
            expected,
        )

    def test_remove_last_node_at_eof_without_trailing_newline(self) -> None:
        """AI: Removing a final node at EOF should not crash and should keep surrounding content intact."""
        factory = PythonFactory(PythonRstNode)
        atu = factory.create_from_text("import DDXA\nfrom TAUT import TestDoubles", "test.py")
        pattern = PythonPatternFactory(factory).create_statements("from TAUT import TestDoubles")
        matches = list(match_pattern(atu.children, pattern))

        assert_that(matches, has_length(1))

        rewriter = ASTRewriter(atu)
        rewriter.remove(matches[0].nodes, False, False)

        assert_that(rewriter.apply_to_string(), equal_to("import DDXA"))


class TestReplace(TestRewrites):
    """AI: Tests for ASTRewriter.replace."""

    @pytest.mark.parametrize(
        ("name", "factory", "code", "include_whitespace", "include_comments", "expected"),
        list(
            Factories.extend(
                [
                    (
                        "void f() { /* c1 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { int aa=4;\n}",
                    ),
                    (
                        "void f() { /* c1 */ /* c2 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { /* c1 */ int aa=4;\n}",
                    ),
                    (
                        "void f() { // c1\n int a=3;\n}",
                        True,
                        True,
                        "void f() { int aa=4;\n}",
                    ),
                    (
                        "void f() { // c1\n //c2\n int a=3;\n}",
                        True,
                        True,
                        "void f() { // c1\n int aa=4;\n}",
                    ),
                    (
                        "void f() { int a=3;    \n}",
                        True,
                        True,
                        "void f() { int aa=4;\n}",
                    ),
                    (
                        "void f() { int a=3; //c1    \n}",
                        True,
                        True,
                        "void f() { int aa=4;\n}",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "void f() { int aa=4; }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "void f() { int aa=4; }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "void f() { int aa=4; /*c1    \n */ }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "/* out scope */ void f() { int aa=4; }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "/* out scope */ void f() { int aa=4; }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "/* out scope */ void f() { int aa=4; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        False,
                        "void f() { int aa=4; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "void f() { int aa=4; /*c1    \n */ }",
                    ),
                    # siblings with comments
                    (
                        "void f() { int x=2; /* c1 */ int a=3; //c2\n int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /* c1 */ int aa=4;\n int b=4; }",
                    ),
                    (
                        "void f() { //cx\nint x=2; //ca\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { //cx\nint x=2; //ca\n int aa=4;\n int b=4;//cb \n}",
                    ),
                    (
                        "void f() { int x=2; /*ca*/ int a=3; /*caa \n nl*/ int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /*ca*/ int aa=4; int b=4; }",
                    ),
                ],
            ),
        ),
    )
    def test(
        self,
        name: str,
        factory: ASTFactory,
        code: str,
        *,
        include_whitespace: bool,
        include_comments: bool,
        expected: str,
    ) -> None:
        """AI: Apply ASTRewriter.replace to the matched declaration and assert the resulting text matches expected."""
        self.do_test(
            ASTRewriter.replace,
            factory,
            code,
            "int aa=4;",
            include_whitespace,
            include_comments,
            expected,
        )


class TestInsertBeforeSingleLine(TestRewrites):
    """AI: Tests for ASTRewriter.insert_before with a single-line insertion."""

    @pytest.mark.parametrize(
        ("name", "factory", "code", "include_whitespace", "include_comments", "expected"),
        list(
            Factories.extend(
                [
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "/* out scope */ void f() { int aa=4;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "/* out scope */ void f() { int aa=4;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "/* out scope */ void f() { int aa=4; int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { /* c1 */ /* c2 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { /* c1 */ int aa=4;\n /* c2 */ int a=3;\n}",
                    ),
                    (
                        "void f() { /* c1 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { int aa=4;\n /* c1 */ int a=3;\n}",
                    ),
                    (
                        "void f() { // c1\n //c2\n int a=3;\n}",
                        True,
                        True,
                        "void f() { // c1\n int aa=4;\n //c2\n int a=3;\n}",
                    ),
                    (
                        "void f() { // c1\n int a=3;\n}",
                        True,
                        True,
                        "void f() { int aa=4;\n // c1\n int a=3;\n}",
                    ),
                    (
                        "void f() { //cx\n int x=2; //ca\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { //cx\n int x=2; //ca\n int aa=4;\n int a=3; //caa\n int b=4;//cb \n}",
                    ),
                    (
                        "void f() { int a=3;    \n}",
                        True,
                        True,
                        "void f() { int aa=4;\n int a=3;    \n}",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "void f() { int aa=4;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "void f() { int aa=4;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        False,
                        "void f() { int aa=4; int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "void f() { int aa=4; int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; //c1    \n}",
                        True,
                        True,
                        "void f() { int aa=4;\n int a=3; //c1    \n}",
                    ),
                    (
                        "void f() { int x=2; /*ca*/ int a=3; /*caa \n nl*/ int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /*ca*/ int aa=4; int a=3; /*caa \n nl*/ int b=4; }",
                    ),
                    (
                        "void f() { int x=2; /* c1 */ int a=3; //c2\n int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /* c1 */ int aa=4;\n int a=3; //c2\n int b=4; }",
                    ),
                    (
                        "void f() { int x=2; //c1\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { int x=2; //c1\n int aa=4;\n int a=3; //caa\n int b=4;//cb \n}",
                    ),
                ],
            ),
        ),
    )
    def test(
        self,
        name: str,
        factory: ASTFactory,
        code: str,
        *,
        include_whitespace: bool,
        include_comments: bool,
        expected: str,
    ) -> None:
        """AI: Apply ASTRewriter.insert_before with a single-line insertion and assert the resulting text matches expected."""
        self.do_test(
            ASTRewriter.insert_before,
            factory,
            code,
            "int aa=4;",
            include_whitespace,
            include_comments,
            expected,
        )


class TestInsertBeforeMultiLine(TestRewrites):
    """AI: Tests for ASTRewriter.insert_before with a multi-line insertion."""

    @pytest.mark.parametrize(
        ("name", "factory", "code", "include_whitespace", "include_comments", "expected"),
        list(
            Factories.extend(
                [
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "/* out scope */ void f() { int aa=4;\n int bb=5;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "/* out scope */ void f() { int aa=4;\n int bb=5;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "/* out scope */ void f() { int aa=4;\n int bb=5; int a=3; /*c1    \n */ }",
                    ),
                    (
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "/* indent 2 */ void f() {\n  int aa=4;\n  int bb=5;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "/* indent 2 */ void f() {\n  int aa=4;\n  int bb=5;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "/* indent 2 */ void f() {\n  int aa=4;\n  int bb=5;  int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { /* c1 */ /* c2 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { /* c1 */ int aa=4;\n int bb=5;\n /* c2 */ int a=3;\n}",
                    ),
                    (
                        "void f() { /* c1 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { int aa=4;\n int bb=5;\n /* c1 */ int a=3;\n}",
                    ),
                    (
                        "void f() { // c1\n //c2\n int a=3;\n}",
                        True,
                        True,
                        "void f() { // c1\n int aa=4;\n int bb=5;\n //c2\n int a=3;\n}",
                    ),
                    (
                        "void f() { // c1\n int a=3;\n}",
                        True,
                        True,
                        "void f() { int aa=4;\n int bb=5;\n // c1\n int a=3;\n}",
                    ),
                    (
                        "void f() { //cx\n int x=2; //ca\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { //cx\n int x=2; //ca\n int aa=4;\n int bb=5;\n int a=3; //caa\n int b=4;//cb \n}",
                    ),
                    (
                        "void f() { int a=3;    \n}",
                        True,
                        True,
                        "void f() { int aa=4;\n int bb=5;\n int a=3;    \n}",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "void f() { int aa=4;\n int bb=5;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "void f() { int aa=4;\n int bb=5;int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        False,
                        "void f() { int aa=4;\n int bb=5; int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "void f() { int aa=4;\n int bb=5; int a=3; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; //c1    \n}",
                        True,
                        True,
                        "void f() { int aa=4;\n int bb=5;\n int a=3; //c1    \n}",
                    ),
                    (
                        "void f() { int x=2; /*ca*/ int a=3; /*caa \n nl*/ int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /*ca*/ int aa=4;\n int bb=5; int a=3; /*caa \n nl*/ int b=4; }",
                    ),
                    (
                        "void f() { int x=2; /* c1 */ int a=3; //c2\n int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /* c1 */ int aa=4;\n int bb=5;\n int a=3; //c2\n int b=4; }",
                    ),
                    (
                        "void f() { int x=2; //c1\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { int x=2; //c1\n int aa=4;\n int bb=5;\n int a=3; //caa\n int b=4;//cb \n}",
                    ),
                ],
            ),
        ),
    )
    def test(
        self,
        name: str,
        factory: ASTFactory,
        code: str,
        *,
        include_whitespace: bool,
        include_comments: bool,
        expected: str,
    ) -> None:
        """AI: Apply ASTRewriter.insert_before with a multi-line insertion and assert the resulting text matches expected."""
        self.do_test(
            ASTRewriter.insert_before,
            factory,
            code,
            "int aa=4;\nint bb=5;",
            include_whitespace,
            include_comments,
            expected,
        )


class TestInsertAfterSingleLine(TestRewrites):
    """AI: Tests for ASTRewriter.insert_after with a single-line insertion."""

    @pytest.mark.parametrize(
        ("name", "factory", "code", "include_whitespace", "include_comments", "expected"),
        list(
            Factories.extend(
                [
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "/* out scope */ void f() { int a=3;int aa=4; /*c1    \n */ }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "/* out scope */ void f() { int a=3; /*c1    \n */int aa=4; }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "/* out scope */ void f() { int a=3; /*c1    \n */ int aa=4; }",
                    ),
                    (
                        "void f() { /* c1 */ /* c2 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { /* c1 */ /* c2 */ int a=3;\n int aa=4;\n}",
                    ),
                    (
                        "void f() { /* c1 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { /* c1 */ int a=3;\n int aa=4;\n}",
                    ),
                    (
                        "void f() { // c1\n //c2\n int a=3;\n}",
                        True,
                        True,
                        "void f() { // c1\n //c2\n int a=3;\n int aa=4;\n}",
                    ),
                    (
                        "void f() { // c1\n int a=3;\n}",
                        True,
                        True,
                        "void f() { // c1\n int a=3;\n int aa=4;\n}",
                    ),
                    (
                        "void f() { //cx\nint x=2; //ca\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { //cx\nint x=2; //ca\n int a=3; //caa\n int aa=4;\n int b=4;//cb \n}",
                    ),
                    (
                        "void f() { int a=3;    \n}",
                        True,
                        True,
                        "void f() { int a=3;    \n int aa=4;\n}",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "void f() { int a=3;int aa=4; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "void f() { int a=3; /*c1    \n */int aa=4; }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        False,
                        "void f() { int a=3; int aa=4; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "void f() { int a=3; /*c1    \n */ int aa=4; }",
                    ),
                    (
                        "void f() { int a=3; //c1    \n}",
                        True,
                        True,
                        "void f() { int a=3; //c1    \n int aa=4;\n}",
                    ),
                    (
                        "void f() { int x=2; /*ca*/ int a=3; /*caa \n nl*/ int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /*ca*/ int a=3; /*caa \n nl*/ int aa=4; int b=4; }",
                    ),
                    (
                        "void f() { int x=2; /* c1 */ int a=3; //c2\n int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /* c1 */ int a=3; //c2\n int aa=4;\n int b=4; }",
                    ),
                    (
                        "void f() { int x=2; //c1\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { int x=2; //c1\n int a=3; //caa\n int aa=4;\n int b=4;//cb \n}",
                    ),
                ],
            ),
        ),
    )
    def test(
        self,
        name: str,
        factory: ASTFactory,
        code: str,
        *,
        include_whitespace: bool,
        include_comments: bool,
        expected: str,
    ) -> None:
        """AI: Apply ASTRewriter.insert_after with a single-line insertion and assert the resulting text matches expected."""
        self.do_test(
            ASTRewriter.insert_after,
            factory,
            code,
            "int aa=4;",
            include_whitespace,
            include_comments,
            expected,
        )


class TestInsertAfterMultiLine(TestRewrites):
    """AI: Tests for ASTRewriter.insert_after with a multi-line insertion."""

    @pytest.mark.parametrize(
        ("name", "factory", "code", "include_whitespace", "include_comments", "expected"),
        list(
            Factories.extend(
                [
                    (
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "/* indent 2 */ void f() {\n  int a=3;int aa=4;\n  int bb=5; /*c1    \n */ }",
                    ),
                    (
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */int aa=4;\n  int bb=5; }",
                    ),
                    (
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "/* indent 2 */ void f() {\n  int a=3; /*c1    \n */  int aa=4;\n  int bb=5; }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "/* out scope */ void f() { int a=3;int aa=4;\n int bb=5; /*c1    \n */ }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "/* out scope */ void f() { int a=3; /*c1    \n */int aa=4;\n int bb=5; }",
                    ),
                    (
                        "/* out scope */ void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "/* out scope */ void f() { int a=3; /*c1    \n */ int aa=4;\n int bb=5; }",
                    ),
                    (
                        "void f() { /* c1 */ /* c2 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { /* c1 */ /* c2 */ int a=3;\n int aa=4;\n int bb=5;\n}",
                    ),
                    (
                        "void f() { /* c1 */ int a=3;\n}",
                        True,
                        True,
                        "void f() { /* c1 */ int a=3;\n int aa=4;\n int bb=5;\n}",
                    ),
                    (
                        "void f() { // c1\n //c2\n int a=3;\n}",
                        True,
                        True,
                        "void f() { // c1\n //c2\n int a=3;\n int aa=4;\n int bb=5;\n}",
                    ),
                    (
                        "void f() { // c1\n int a=3;\n}",
                        True,
                        True,
                        "void f() { // c1\n int a=3;\n int aa=4;\n int bb=5;\n}",
                    ),
                    (
                        "void f() { //cx\nint x=2; //ca\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { //cx\nint x=2; //ca\n int a=3; //caa\n int aa=4;\n int bb=5;\n int b=4;//cb \n}",
                    ),
                    (
                        "void f() { int a=3;    \n}",
                        True,
                        True,
                        "void f() { int a=3;    \n int aa=4;\n int bb=5;\n}",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        False,
                        "void f() { int a=3;int aa=4;\n int bb=5; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        False,
                        True,
                        "void f() { int a=3; /*c1    \n */int aa=4;\n int bb=5; }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        False,
                        "void f() { int a=3; int aa=4;\n int bb=5; /*c1    \n */ }",
                    ),
                    (
                        "void f() { int a=3; /*c1    \n */ }",
                        True,
                        True,
                        "void f() { int a=3; /*c1    \n */ int aa=4;\n int bb=5; }",
                    ),
                    (
                        "void f() { int a=3; //c1    \n}",
                        True,
                        True,
                        "void f() { int a=3; //c1    \n int aa=4;\n int bb=5;\n}",
                    ),
                    (
                        "void f() { int x=2; /*ca*/ int a=3; /*caa \n nl*/ int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /*ca*/ int a=3; /*caa \n nl*/ int aa=4;\n int bb=5; int b=4; }",
                    ),
                    (
                        "void f() { int x=2; /* c1 */ int a=3; //c2\n int b=4; }",
                        True,
                        True,
                        "void f() { int x=2; /* c1 */ int a=3; //c2\n int aa=4;\n int bb=5;\n int b=4; }",
                    ),
                    (
                        "void f() { int x=2; //c1\n int a=3; //caa\n int b=4;//cb \n}",
                        True,
                        True,
                        "void f() { int x=2; //c1\n int a=3; //caa\n int aa=4;\n int bb=5;\n int b=4;//cb \n}",
                    ),
                ],
            ),
        ),
    )
    def test(
        self,
        name: str,
        factory: ASTFactory,
        code: str,
        *,
        include_whitespace: bool,
        include_comments: bool,
        expected: str,
    ) -> None:
        """AI: Apply ASTRewriter.insert_after with a multi-line insertion and assert the resulting text matches expected."""
        self.do_test(
            ASTRewriter.insert_after,
            factory,
            code,
            "int aa=4;\nint bb=5;",
            include_whitespace,
            include_comments,
            expected,
        )


class TestComposeReplacement:
    """AI: Tests composing a replacement pattern from a match's placeholder bindings."""

    @pytest.mark.parametrize(
        ("_", "factory", "statements", "extra_declarations", "replacement"),
        Factories.extend(
            [
                (
                    "if($exp){$$before;b=$d1;$$after;}else{$$before;b=$d2;$$after;}",
                    [],
                    {"$$before; b = ($exp) ? $d1:$d2; $$after;": "int a=1;int b=2;int c=3;int d=4;void f(){c++;b=(a==1)?2:3;d++;}"},
                ),
            ],
        ),
    )
    def test_args(
        self,
        _: str,
        factory: ASTFactory,
        statements: str,
        extra_declarations: list[str],
        replacement: dict[str, str],
    ) -> None:
        """AI: Verify replace rewrites a matched if/else pattern into a ternary assignment using the placeholder bindings."""
        code = """
            int a = 1;
            int b = 2;
            int c = 3;
            int d = 4;
            void f(){
                if (a==1) {
                    c++;
                    b = 2;
                    d++;
                }
                else {
                    c++;
                    b = 3;
                    d++;
                }
            }
            """
        atu = factory.create_from_text(code, "test.cpp")
        stmt_nodes = CPatternFactory(factory).create_statements(statements, extra_declarations=extra_declarations)
        matches = list(match for match in match_pattern([atu], stmt_nodes) if match.nodes[0].is_part_of_translation_unit())
        assert_that(matches, has_length(1), "Expected one match")
        assert_that(replacement.items(), has_length(1), "Expected one replacement item")
        for match, exp in zip(matches, replacement.items(), strict=True):
            rewriter = ASTRewriter(match.nodes[0].root)
            org, expected = exp
            rewriter.replace(org, match)
            actual = rewriter.apply_to_string()
            assert_that(compress(expected), equal_to(compress(actual)))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            ("def f():\n    x = compute(1, 2)\n    return x\n", "def f():\n    y = compute(1, 2)\n    x = y\n    return x\n"),
            ("def f():\n    x = [1, 2]\n    return x\n", "def f():\n    y = [1, 2]\n    x = y\n    return x\n"),
        ],
    )
    def test_python_placeholder_replacement(self, source: str, expected: str) -> None:
        """Verify replacing a PatternMatch on a Python tree expands its placeholders into the new text."""
        root = PythonRstNode.load_from_text(source, "test.py")
        pattern = PythonPatternFactory(PythonFactory(PythonRstNode)).create_statements("x = $value")
        rewriter = ASTRewriter(root)
        for match in match_pattern([root], pattern):
            rewriter.replace("y = $value\nx = y", match, include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "find", "replacement", "expected"),
        [
            (
                "if TYPE_CHECKING:\n    from a import X\n    import b as B\n\n\ndef f(x: X) -> B.Y: ...\n",
                "if TYPE_CHECKING:\n    $$includes",
                "$$includes",
                "from a import X\nimport b as B\n\n\ndef f(x: X) -> B.Y: ...\n",
            ),
            (
                "def f():\n    if TYPE_CHECKING:\n        first()\n        second()\n        third()\n    return 0\n",
                "if TYPE_CHECKING:\n    $$includes",
                "$$includes",
                "def f():\n    first()\n    second()\n    third()\n    return 0\n",
            ),
            (
                "if TYPE_CHECKING:\n    from a import (\n        X,  # x\n        Y,\n    )\n    import b\n",
                "if TYPE_CHECKING:\n    $$includes",
                "$$includes",
                "from a import (\n    X,  # x\n    Y,\n)\nimport b\n",
            ),
            (
                "if TYPE_CHECKING:\n    from a import X  # café\n    import b\n",
                "if TYPE_CHECKING:\n    $$includes",
                "$$includes",
                "from a import X  # café\nimport b\n",
            ),
            ("f(1, 2)\n", "f($$args)", "g($$args)", "g(1, 2)\n"),
        ],
    )
    def test_python_multi_node_placeholder(self, source: str, find: str, replacement: str, expected: str) -> None:
        """Verify a `$$` placeholder bound to several nodes expands to all of them, keeping their text and layout."""
        root = PythonRstNode.load_from_text(source, "test.py")
        pattern = PythonPatternFactory(PythonFactory(PythonRstNode)).create_statements(find)
        rewriter = ASTRewriter(root)
        for match in match_pattern([root], pattern):
            rewriter.replace(replacement, match, include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "find", "replacement", "expected"),
        [
            (ATTRIBUTE, ATTRIBUTE_PATTERN, "pass", "pass\n"),
            (ATTRIBUTE, ATTRIBUTE_PATTERN, "g($o).$a", "g(x).y\n"),
        ],
    )
    def test_python_placeholder_bound_to_text(self, source: str, find: str, replacement: str, expected: str) -> None:
        """Verify a placeholder bound to a name as text expands to that name, and is ignored when the text lacks it."""
        root = PythonRstNode.load_from_text(source, "test.py")
        pattern = PythonPatternFactory(PythonFactory(PythonRstNode)).create_statements(find)
        rewriter = ASTRewriter(root)
        for match in match_pattern([root], pattern):
            rewriter.replace(replacement, match, include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "replacement", "expected"),
        [
            pytest.param("def f[T](x: T) -> T:\n    return x\n", "", "def f(x: T) -> T:\n    return x\n", id="remove"),
            pytest.param("class C[T, U]:\n    pass\n", "[U]", "class C[U]:\n    pass\n", id="replace"),
        ],
    )
    def test_python_type_parameters_replaced_as_one_text_segment(self, source: str, replacement: str, expected: str) -> None:
        """Verify the type parameters of a definition, brackets included, are replaced as one continuous text segment."""
        root = PythonRstNode.load_from_text(source, "test.py")
        type_parameters = next(node for node in traverse(root) if node.name == "type_params" and node.children)
        rewriter = ASTRewriter(root)
        rewriter.replace(replacement, [type_parameters], include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "find", "replacement", "transforms", "expected"),
        [
            (
                "if TYPE_CHECKING:\n    from a import X\n    import b as B\n",
                "if TYPE_CHECKING:\n    $$includes",
                "$$includes",
                {"$$includes": "lazy {}".format},
                "lazy from a import X\nlazy import b as B\n",
            ),
            (
                "if TYPE_CHECKING:\n    from a import (\n        X,  # x\n        Y,\n    )\n    import b\n",
                "if TYPE_CHECKING:\n    $$includes",
                "$$includes",
                {"$$includes": "lazy {}".format},
                "lazy from a import (\n    X,  # x\n    Y,\n)\nlazy import b\n",
            ),
            ("f(a, b)\n", "f($x, $y)", "g($y, $x)", {"$x": str.upper}, "g(b, A)\n"),
        ],
    )
    def test_python_placeholder_transform(
        self,
        source: str,
        find: str,
        replacement: str,
        transforms: dict[str, Callable[[str], str]],
        expected: str,
    ) -> None:
        """Verify `transforms` rewrites the text of each node bound to its placeholder, and leaves other placeholders as they are."""
        root = PythonRstNode.load_from_text(source, "test.py")
        pattern = PythonPatternFactory(PythonFactory(PythonRstNode)).create_statements(find)
        rewriter = ASTRewriter(root)
        for match in match_pattern([root], pattern):
            rewriter.replace(replacement, match, include_whitespace=False, include_comments=False, transforms=transforms)
        assert_that(rewriter.apply_to_string(), equal_to(expected))

    def test_python_multi_node_placeholder_with_nested_rewrite(self) -> None:
        """Verify a rewrite inside one of the nodes bound to a `$$` placeholder is kept when the placeholder expands."""
        root = PythonRstNode.load_from_text("def f():\n    if TYPE_CHECKING:\n        first()\n        second()\n    return 0\n", "test.py")
        pattern = PythonPatternFactory(PythonFactory(PythonRstNode)).create_statements("if TYPE_CHECKING:\n    $$includes")
        match = match_pattern([root], pattern)[0]
        callee = match.expansions["$$includes"][1].children[0].children[0]
        rewriter = ASTRewriter(root)
        rewriter.replace("two", callee, include_whitespace=False, include_comments=False)
        rewriter.replace("$$includes", match, include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to("def f():\n    first()\n    two()\n    return 0\n"))

    @pytest.mark.parametrize(
        "factory",
        [
            pytest.param(
                factory,
                id=name,
                marks=[
                    pytest.mark.xfail(
                        sys.platform == "win32",
                        strict=True,
                        reason="clang_json sends the code to clang with CRLF line endings on Windows, so offsets shift",
                    ),
                ]
                if name == "clang_json"
                else [],
            )
            for name, factory in Factories.factories
        ],
    )
    def test_c_multi_statement_placeholder(self, factory: ASTFactory) -> None:
        """Verify a `$$` placeholder bound to several C statements expands to all of them."""
        code = "int a = 1;\nint c = 2;\nint d = 3;\nvoid f(){\n    if (a) {\n        c++;\n        d++;\n    }\n}\n"
        atu = factory.create_from_text(code, "test.cpp")
        pattern = CPatternFactory(factory).create_statements("if($e){$$body;}")
        matches = [match for match in match_pattern([atu], pattern) if match.nodes[0].is_part_of_translation_unit()]
        assert_that(matches, has_length(1), "Expected one match")
        rewriter = ASTRewriter(atu)
        rewriter.replace("$$body;", matches[0])
        assert_that(compress(rewriter.apply_to_string()), equal_to(compress("int a=1;int c=2;int d=3;void f(){c++;d++;}")))

    def test_get_node_in_match_pattern(self, mocker: MockerFixture) -> None:
        """AI: Verify _RewriteAction._get_nodes resolves a node's referenced_by chain back to the original node."""
        node = mocker.Mock()
        reference = mocker.Mock()
        node.referenced_by = [reference, reference]
        reference.node = node
        pattern_match = PatternMatch([node, node, node], {}, [])
        n = _RewriteAction._get_nodes([pattern_match])[0]
        assert_that(n, same_instance(node))

    @pytest.mark.skip("fail on empty nodes")
    def test_get_node_in_match_pattern_on_empty_pattern(self) -> None:
        """AI: Verify __get_texts raises/returns gracefully when given an empty node list (currently fails)."""
        it = _RewriteActions([], sys.getfilesystemencoding(), True)
        text = it._RewriteActions__get_texts([])
        assert_that(text, equal_to("node"))

    def test_get_text_from_rewrite(self, mocker: MockerFixture) -> None:
        """AI: Verify __get_texts extracts the node's text slice from its binary file content."""
        node = mocker.Mock()
        node.root = node
        node.binary_file_content = lambda: b"int x =0;"
        node.offset = 0
        node.extended_end_offset = 8
        node.text = "int x =0"

        it = _RewriteActions(node, sys.getfilesystemencoding(), True)
        text = it._RewriteActions__get_texts([node])
        assert_that(text, equal_to("int x =0"))


class TestAroundComposition:
    """Test case to capture the requirements for `around` functionality that is composable."""

    @pytest.mark.skip(
        "TODO: Test fails due to two issues\n  1. order of inserts ([  )]\n  2. insert around whole pattern, not placeholder.",
    )
    def test_around(self) -> None:
        """AI: Verify two composed insert_before/insert_after pairs around the same placeholder nest correctly (currently fails)."""
        # set up
        factory = PythonFactory(PythonRstNode)
        atu = factory.create_from_text("x = a", "temp.py")
        pattern = PythonPatternFactory(factory).create_expression("x = $a")
        matches = list(find_all([atu], [pattern]))  # Use list, since we want to access its content multiple times
        assert matches, "A match expected"
        nrof_matches = len(matches)
        assert nrof_matches == 1, f"One match expected, yet got {nrof_matches}"
        placeholder = matches[0].expansions["$a"]

        rewriter = ASTRewriter(atu)

        # execute
        ## first pair
        rewriter.insert_before("(", placeholder)
        rewriter.insert_after(")", placeholder)

        ## second pair
        rewriter.insert_before("[", placeholder)
        rewriter.insert_after("]", placeholder)

        # verify
        assert_that(rewriter.apply_to_string(), equal_to("x = [ ( a ) ]"), "Unexpected replacement")


class TestContainedOperations:
    """Tests that a change is ignored when a replacement contains it, see the rewrite semantics."""

    @staticmethod
    def _rewriter_for_product() -> tuple[ASTRewriter, PatternMatch, PatternMatch]:
        """Return a rewriter for `x = a * b`, the match of `a * b`, and the match of its operand `a`."""
        factory = PythonFactory(PythonRstNode)
        root = factory.create_from_text("x = a * b", "temp.py")
        patterns = PythonPatternFactory(factory)
        product = match_pattern([root], [patterns.create_expression("a * b")])[0]
        operand = match_pattern([root], [patterns.create_expression("a")])[0]
        return ASTRewriter(root), product, operand

    @pytest.mark.parametrize("outer_first", [pytest.param(True, id="outer_first"), pytest.param(False, id="inner_first")])
    @pytest.mark.parametrize(
        ("method", "texts"),
        [
            pytest.param("replace", ["term"], id="replace"),
            pytest.param("remove", [], id="remove"),
            pytest.param("insert_before", ["term"], id="prepend"),
            pytest.param("insert_after", ["term"], id="append"),
        ],
    )
    def test_change_inside_a_replaced_node_is_ignored(self, method: str, texts: list[str], *, outer_first: bool) -> None:
        """Verify that only the replacement of `a * b` is applied when its operand `a` is changed too, in either order."""
        rewriter, product, operand = self._rewriter_for_product()
        if outer_first:
            rewriter.replace("product", product)
        getattr(rewriter, method)(*texts, operand)
        if not outer_first:
            rewriter.replace("product", product)
        assert_that(rewriter.apply_to_string(), equal_to("x = product"))

    def test_conflicting_changes_inside_a_replaced_node_are_ignored(self) -> None:
        """Verify that two different replacements of the operand `a` do not conflict when `a * b` is replaced too."""
        rewriter, product, operand = self._rewriter_for_product()
        rewriter.replace("product", product)
        rewriter.replace("first", operand)
        rewriter.replace("second", operand)
        assert_that(rewriter.apply_to_string(), equal_to("x = product"))

    @pytest.mark.parametrize("outer_first", [pytest.param(True, id="outer_first"), pytest.param(False, id="inner_first")])
    def test_replaced_match_inside_a_replaced_match_is_ignored(self, *, outer_first: bool) -> None:
        """Verify that replacing an outer and an inner match gives the same code as replacing the outer match."""
        factory = PythonFactory(PythonRstNode)
        root = factory.create_from_text("f(f(x))\n", "temp.py")
        pattern = [PythonPatternFactory(factory).create_expression("f($$args)")]
        matches = match_pattern([root], pattern, contained=True)
        assert_that(matches, has_length(2))
        rewriter = ASTRewriter(root)
        for match in matches if outer_first else reversed(matches):
            rewriter.replace("g($$args)", match, include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to("g(f(x))\n"))

    def test_ignored_match_of_several_statements_keeps_its_code(self) -> None:
        """Verify that code captured by the outer match is kept when an ignored match covers several of its statements."""
        factory = PythonFactory(PythonRstNode)
        root = factory.create_from_text("if a:\n    first()\n    second()\n", "temp.py")
        patterns = PythonPatternFactory(factory)
        outer = match_pattern([root], patterns.create_statements("if $c:\n    $$body"))[0]
        inner = match_pattern([root], patterns.create_statements("first()\nsecond()"))[0]
        rewriter = ASTRewriter(root)
        rewriter.replace("$$body", outer, include_whitespace=False, include_comments=False)
        rewriter.replace("both()", inner, include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to("first()\nsecond()\n"))


@pytest.mark.parametrize(
    "indentation",
    [
        pytest.param("    ", id="spaces"),
        pytest.param("\t", id="tab"),
        pytest.param("\t\t", id="two-tabs"),
        pytest.param("  \t", id="spaces-and-tab"),
    ],
)
class TestIndentation:
    """Tests that new code gets the indentation of the statement it is placed at, whether that has spaces or tabs."""

    @staticmethod
    def _rewriter(indentation: str) -> tuple[ASTRewriter, PatternMatch]:
        """Return a rewriter for a block of the statements `a` and `b` with indentation, and the match of `a`."""
        root = PythonCstNode.load_from_text(f"if X:\n{indentation}a\n{indentation}b\n")
        pattern = PythonPatternFactory(PythonFactory(PythonCstNode)).create_statements("a")
        return ASTRewriter(root), match_pattern(root.children, pattern)[0]

    def test_replace(self, indentation: str) -> None:
        """Each line of a replacement is indented, and keeps its own indentation after that."""
        rewriter, statement = self._rewriter(indentation)
        rewriter.replace("if Y:\n    c", statement)
        assert_that(rewriter.apply_to_string(), equal_to(f"if X:\n{indentation}if Y:\n{indentation}    c\n{indentation}b\n"))

    def test_insert_before(self, indentation: str) -> None:
        """Each line inserted before a statement is indented, and the statement keeps its indentation."""
        rewriter, statement = self._rewriter(indentation)
        rewriter.insert_before("c\nd", statement)
        assert_that(rewriter.apply_to_string(), equal_to("if X:\n" + "".join(f"{indentation}{name}\n" for name in "cdab")))

    def test_insert_after(self, indentation: str) -> None:
        """Each line inserted after a statement is indented."""
        rewriter, statement = self._rewriter(indentation)
        rewriter.insert_after("c\nd", statement)
        assert_that(rewriter.apply_to_string(), equal_to("if X:\n" + "".join(f"{indentation}{name}\n" for name in "acdb")))

    def test_remove(self, indentation: str) -> None:
        """Removing a statement removes its line."""
        rewriter, statement = self._rewriter(indentation)
        rewriter.remove(statement)
        assert_that(rewriter.apply_to_string(), equal_to(f"if X:\n{indentation}b\n"))


class TestCommentBesideAReplacedStatement:
    """Tests that a comment beside a statement, its child in the CST, can be changed when the statement is replaced."""

    @staticmethod
    def _first_of_kind(root: PythonCstNode, parser_kind: str) -> PythonCstNode:
        """Return the first node with parser_kind in the tree of root."""
        return next(node for node in traverse(root) if node.parser_kind == parser_kind)

    @pytest.mark.parametrize("statement_first", [pytest.param(True, id="statement_first"), pytest.param(False, id="comment_first")])
    @pytest.mark.parametrize(
        ("code", "include_comments", "expected"),
        [
            pytest.param("# old\nx = 1\n", False, "# new\ny = 2\n", id="above"),
            pytest.param("x = 1  # old\n", False, "y = 2  # new\n", id="after"),
            pytest.param("x = 1\n# old\n", False, "y = 2\n# new\n", id="below"),
            pytest.param("# old\nx = 1\n", True, "y = 2\n", id="above_and_replaced_too"),
            pytest.param("x = 1  # old\n", True, "y = 2\n", id="after_and_replaced_too"),
            pytest.param("a\n# old\nx = 1\n", False, "a\n# new\ny = 2\n", id="between_statements"),
            pytest.param("def f():\n    # old\n    x = 1\n", False, "def f():\n    # new\n    y = 2\n", id="in_a_body"),
        ],
    )
    def test_comment_and_statement_are_replaced(self, code: str, expected: str, *, include_comments: bool, statement_first: bool) -> None:
        """Verify that the change of the comment is ignored only when the replacement of the statement includes the comment."""
        root = PythonCstNode.load_from_text(code)
        rewriter = ASTRewriter(root)
        replacements = [("y = 2", "Assign", include_comments), ("# new", "Comment", False)]
        for text, parser_kind, with_comments in replacements if statement_first else reversed(replacements):
            target = self._first_of_kind(root, parser_kind)
            rewriter.replace(text, target, include_whitespace=False, include_comments=with_comments)
        assert_that(rewriter.apply_to_string(), equal_to(expected))

    def test_comment_beside_a_captured_statement_is_not_in_its_text(self) -> None:
        """Verify that the text of a captured statement does not get the change of the comment above it."""
        root = PythonCstNode.load_from_text("if a:\n    # old\n    x = 1\n")
        match = PatternMatch([self._first_of_kind(root, "If")], {"$$body": [self._first_of_kind(root, "Assign")]}, [])
        rewriter = ASTRewriter(root)
        rewriter.replace("$$body", match)
        rewriter.replace("# new", self._first_of_kind(root, "Comment"), include_whitespace=False, include_comments=False)
        assert_that(rewriter.apply_to_string(), equal_to("x = 1\n"))


class TestOverlappingOperations:
    """Test case to capture the requirements for partly overlapping operations: an exception is raised.

    See https://github.com/TNO/Renaissance-Experiments/wiki/Transform-%E2%80%90-AST%E2%80%90aware-changes#scenario-overlapping-changes
    """

    def setup(self) -> tuple[ASTRewriter, PatternMatch]:
        """AI: Build a rewriter and a single match for 'def f(a,b,c): pass' against pattern 'def f($a,$b,$c): pass'."""
        code: str = """
def f(a,b,c):
    pass
"""

        pattern: str = """
def f($a,$b,$c):
    pass
"""

        factory = ASTFactory(PythonRstNode, [])
        atu = factory.create_from_text(code, "temp.py")
        pattern = PythonPatternFactory(factory).create(pattern)
        matches = list(find_all([atu], [pattern]))  # Use list, since we want to access its content multiple times
        assert matches, "A match expected"
        nrof_matches = len(matches)
        assert nrof_matches == 1, f"One match expected, yet got {nrof_matches}"
        match = matches[0]

        rewriter = ASTRewriter(atu)
        return rewriter, match

    @pytest.mark.skip(
        "it is not correctly implementing: https://github.com/TNO/Renaissance-Experiments/wiki/Transform-%E2%80%90-AST%E2%80%90aware-changes#scenario-contained-changes",
    )
    def test_overlapping_replaces(self) -> None:
        """AI: Verify apply_to_string raises when two replace operations target partially overlapping placeholder ranges."""
        rewriter, match = self.setup()
        placeholder_a = match.expansions["$a"]
        placeholder_b = match.expansions["$b"]
        placeholder_c = match.expansions["$c"]

        rewriter.replace("any", [placeholder_a, placeholder_b])
        rewriter.replace("ANY", [placeholder_b, placeholder_c])

        with pytest.raises(
            Exception,
            match=(
                r"Conflicting rewrites queued for overlapping source ranges "
                r"\(\d+-\d+ and \d+-\d+\) "
                r"in the same file - applying both would corrupt the output\."
            ),
        ):
            rewriter.apply_to_string()


class TestSyntaxAwareNestedComposition:
    """Test Class for Syntax Aware Nested / Hierarchical Compositions.

    In Python
    * Prepend before parent and (first) child
      See https://github.com/TNO/Renaissance-Experiments/wiki/Transform-%E2%80%90-AST%E2%80%90aware-changes#scenario-combination-of-multiple-prepends
    * Append after parent and (last) child
      See https://github.com/TNO/Renaissance-Experiments/wiki/Transform-%E2%80%90-AST%E2%80%90aware-changes#scenario-combination-of-multiple-appends.
    """

    def setup(self) -> tuple[ASTRewriter, PatternMatch]:
        """AI: Build a rewriter and a single match for the expression 'x = a * b' against pattern '$a * $b'."""
        factory = ASTFactory(PythonRstNode, [])
        atu = factory.create_from_text("x = a * b", "temp.py")
        pattern = PythonPatternFactory(factory).create_expression("$a * $b")
        matches = list(find_all([atu], [pattern]))  # Use list, since we want to access its content multiple times
        assert matches, "A match expected"
        nrof_matches = len(matches)
        assert nrof_matches == 1, f"One match expected, yet got {nrof_matches}"
        match = matches[0]

        rewriter = ASTRewriter(atu)
        return rewriter, match

    @pytest.mark.skip("TODO: Test fails as prepend of child appears before prepend of parent")
    def test_prepend_child_parent(self) -> None:
        """AI: Verify prepending to the child then the parent nests both insertions in child-before-parent order (currently fails)."""
        rewriter, match = self.setup()
        rewriter.insert_before("4 *", match.expansions["$a"])
        rewriter.insert_before("6 +", match.nodes)
        assert rewriter.apply_to_string() == "x = 6 + 4 * a * b", "Unexpected replacement"
        # TODO: Test fails as prepend of child appears before prepend of parent

    @pytest.mark.skip("TODO: Test fails as prepend of child appears before prepend of parent")
    def test_prepend_parent_child(self) -> None:
        """AI: Verify prepending to the parent then the child nests both insertions in child-before-parent order."""
        rewriter, match = self.setup()
        rewriter.insert_before("6 +", match.nodes)
        rewriter.insert_before("4 *", match.expansions["$a"])
        assert rewriter.apply_to_string() == "x = 6 + 4 * a * b", "Unexpected replacement"

    @pytest.mark.skip("TODO: Test fails as prepend of child appears before prepend of parent")
    def test_append_child_parent(self) -> None:
        """AI: Verify appending to the child then the parent nests both insertions in child-before-parent order."""
        rewriter, match = self.setup()
        rewriter.insert_after("* 4", match.expansions["$b"])
        rewriter.insert_after("+ 6", match.nodes)
        assert rewriter.apply_to_string() == "x = a * b * 4 + 6", "Unexpected replacement"

    @pytest.mark.skip("TODO: Test fails as prepend of child appears before prepend of parent")
    def test_append_parent_child(self) -> None:
        """AI: Verify appending to the parent then the child nests both insertions in child-before-parent order (currently fails)."""
        rewriter, match = self.setup()
        rewriter.insert_after("+ 6", match.nodes)
        rewriter.insert_after("* 4", match.expansions["$b"])
        assert rewriter.apply_to_string() == "x = a * b * 4 + 6", "Unexpected replacement"
        # TODO: Test fails as append of child appears after append of parent


class TestSyntaxAwareAdjacentComposition:
    """Test Class for Syntax Aware Adjacent Compositions.

    In C/C++
    * Consecutive / contiguous nodes - append after first and prepend before second
      See https://github.com/TNO/Renaissance-Experiments/wiki/Transform-%E2%80%90-AST%E2%80%90aware-changes#scenario-combination-of-append-and-prepend-on-consecutive-nodes.

    Note in C/C++ `;` is a terminator that is a part of a statement
         in Python `;` is a separator that can be used to put multiple statements on the same line
    """

    def setup(self, factory: ASTFactory):
        """AI: Build a rewriter and a single match for two adjacent statements 'i++;j++;' against '$stmt1; $stmt2;'."""
        code_text: str = "void f(int i, int j) { i++;j++; }"
        pattern_text: str = " $stmt1; $stmt2; "

        atu = factory.create_from_text(code_text, "test.c")
        pattern = CPatternFactory(factory).create_statements(pattern_text)
        matches = list(find_all([atu], [pattern]))

        assert matches, "A match expected"
        nrof_matches = len(matches)

        assert nrof_matches == 1, f"One match expected, yet got {nrof_matches}"
        match = matches[0]

        rewriter = ASTRewriter(atu)
        return rewriter, match

    @pytest.mark.skip("TODO: implement accordingly")
    def test_first_append_prepend_second(self) -> None:
        """AI: Verify appending after the first statement then prepending before the second nests in source order (not yet implemented)."""
        # setup
        rewriter, match = self.setup(ASTFactory(ClangASTNode))

        # execute
        rewriter.insert_after("++i;", match.expansions["$stmt1"])
        rewriter.insert_before("++j;", match.expansions["$stmt2"])

        # verify
        assert rewriter.apply_to_string() == "void f(int i, int j) { i++;++i;++j;j++; }", "Unexpected replacement"

    @pytest.mark.parametrize(("name", "factory"), Factories.factories)
    @pytest.mark.skip("TODO: implement accordingly")
    def test_prepend_second_first_append(self, name: str, factory: ASTFactory) -> None:
        """AI: Verify prepend-before-second then append-after-first nests in source order, across factories (not yet implemented)."""
        # setup
        rewriter, match = self.setup(factory)

        # execute
        rewriter.insert_before("++j;", match.expansions["$stmt2"])
        rewriter.insert_after("++i;", match.expansions["$stmt1"])

        # verify
        assert rewriter.apply_to_string() == "void f(int i, int j) { i++;++i;++j;j++; }", f"{name}: Unexpected replacement"
