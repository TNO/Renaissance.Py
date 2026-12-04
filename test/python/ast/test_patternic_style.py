# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the Pythonic-style (RST) AST pattern matching."""

import pytest
from hamcrest import assert_that, empty, equal_to, has_length, has_property, is_in, is_not, none, not_, same_instance

from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.match_finder import is_match
from renaissance.syntax_tree.pattern_kind import PatternKind


class TestPythonicStyle:
    """AI: Tests for the Pythonic-style (RST) AST pattern matching."""

    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        """AI: Build the shared Python factory and pattern factory used by the Pythonic-style tests."""
        self.factory = PythonFactory(PythonRstNode)
        self.pattern_factory = PythonPatternFactory(self.factory)

    @pytest.mark.parametrize(
        ("raw", "kind", "op", "name", "expr", "body_length"),
        [
            ("try:\n  pass\nfinally:\n  pass", "Try", "try", "Try", "expr", 1),
            ("try:\n  x()\nexcept* e:\n  pass", "TryStar", "try", "TryStar", "expr", 1),
            ("class name: pass", "ClassDef", "class", "name", "expr", 1),
            ("def name(): pass", "FunctionDef", "function", "name", "expr", 1),
            ("for name in expr:\n  1\n  2\n  pass", "For", "for", "name", "expr", 3),
            ("while expr: pass", "While", "while", "While", "expr", 1),
            ("if expr: pass\nelse: pass ", "If", "if", "If", "expr", 1),
            ("match x:\n  case _:    pass", "Match", "match", "x", "expr", 1),
            ("async for f in fs:  pass", "AsyncFor", "for", "f", "", 1),
            ('async with open("x"): pass', "AsyncWith", "with", "AsyncWith", "", 1),
            ("async def fun(): pass", "AsyncFunctionDef", "function", "fun", "", 1),
        ],
    )
    def test_consistent_name_stmt(self, raw, kind, op, name, expr, body_length) -> None:
        """AI: Verify compound statements (try, class, def, for, while, if, match, async) expose consistent kind/operator/name/body."""
        it = PythonRstNode.load_from_text(raw).body[-1]
        assert_that(it.parser_kind, equal_to(kind))
        assert_that(it.operator, equal_to(op))
        if isinstance(it.name, str):
            assert_that(it.name, equal_to(name))
        # assert_that(it.expr.name, is_(expr))
        assert_that(it.body, has_length(body_length))

    @pytest.mark.parametrize(
        ("raw", "kind", "typ", "name", "op", "value"),
        [
            ("i:int=0", "AnnAssign", "int", "i", "=", 0),
            ("i=0", "Assign", None, "i", "=", 0),
            ("x += 5", "AugAssign", None, "x", "+=", 5),
            ("break", "Break", None, "", "break", None),
            ("assert 0", "Assert", None, "", "assert", 0),
            ("continue", "Continue", None, "", "continue", None),
            ("import x", "Import", None, "x", "import", None),
            ("pass", "Pass", None, "", "pass", None),
        ],
    )
    def test_stmt(self, raw, kind, typ, name, op, value) -> None:
        """AI: Verify simple statements (AnnAssign, Assign, break, assert, etc.) expose consistent kind/name/operator/type/value."""
        it = PythonRstNode.load_from_text(raw).body[-1]
        assert_that(it.parser_kind, equal_to(kind))
        assert_that(it.name, equal_to(name))
        assert_that(it.operator, equal_to(op))
        assert_that(it.type, equal_to(typ))
        assert_that(it.value, equal_to(value))

    @pytest.mark.parametrize(
        ("raw", "kind", "expr"),
        [
            ("fun()", "Expr", "fun()"),
            ("return fun()", "Return", "fun()"),
            ("raise fun()", "Raise", "fun()"),
        ],
    )
    # ('from x import y', 'ImportFrom', None, 'x', 'import', 'y'),
    def test_expr(self, raw, kind, expr) -> None:
        """AI: Verify expression statements (call, return, raise) expose the expected kind and inner expression name."""
        it = PythonRstNode.load_from_text(raw).body[-1]
        assert_that(it.parser_kind, equal_to(kind))
        assert_that(it.expr, has_property("name", expr))

    def test_ann_assign_node(self) -> None:
        """AI: Verify an annotated assignment exposes its name, type annotation, operator, and value."""
        it = PythonRstNode.load_from_text('name:str = "value"').body[-1]

        assert_that(it.name, equal_to("name"))
        assert_that(it.type, equal_to("str"))
        assert_that(it.operator, equal_to("="))
        assert_that(it.value, equal_to("value"))

    def test_assign_node(self) -> None:
        """AI: Verify a plain assignment exposes its name, no type, operator, and value."""
        it = PythonRstNode.load_from_text('name = "value"').body[-1]
        assert_that(it.name, equal_to("name"))
        assert_that(it.type, none())
        assert_that(it.operator, equal_to("="))
        assert_that(it.value, equal_to("value"))

    def test_assign_node_2(self) -> None:
        """AI: Verify an augmented assignment exposes its name, no type, operator, and numeric value."""
        it = PythonRstNode.load_from_text("name += 5").body[-1]
        assert_that(it.name, equal_to("name"))
        assert_that(it.type, none())
        assert_that(it.operator, equal_to("+="))
        assert_that(it.value, equal_to(5))

    def test_python_does_not_parse_dollar(self) -> None:
        """Verify plain Python parsing rejects a bare '$pa'; only the pattern factory accepts placeholders."""
        with pytest.raises(SyntaxError):
            PythonRstNode.load_from_text("$pa")

    def test_python_does_not_parse_dollar_dollar(self) -> None:
        """Verify plain Python parsing rejects a bare '$$pa'; only the pattern factory accepts placeholders."""
        with pytest.raises(SyntaxError):
            PythonRstNode.load_from_text("$$pa")

    def test_kind_is_match_all(self) -> None:
        """AI: Verify a '$$pa' statement pattern has MATCH_ALL pattern kind."""
        PythonPatternFactory(PythonFactory(PythonRstNode))
        simple = self.pattern_factory.create_statement("$$pa")
        assert_that(simple.pattern_kind, equal_to(PatternKind.MATCH_ALL))

    def test_kind_is_match_one(self) -> None:
        """AI: Verify a '$pa' statement pattern has MATCH_ONE pattern kind."""
        simple = self.pattern_factory.create_statement("$pa")
        assert_that(simple.pattern_kind, equal_to(PatternKind.MATCH_ONE))

    def test_match_one_is_not_equal(self) -> None:
        """AI: Verify a MATCH_ONE placeholder pattern is not equal to a concrete node it wasn't matched against."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "test.py")
        PythonPatternFactory(self.factory)
        match_one = self.pattern_factory.create("$pa")
        assert_that(atu.children[0], is_not(equal_to(match_one)))

    def test_is_match_all_stmt(self) -> None:
        """AI: Verify a MATCH_ALL placeholder pattern's node is contained within the parsed module."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "test.py")
        match_all = self.pattern_factory.create_statement("$$pa")
        assert_that(match_all, is_in(atu))

    def test_is_exact_match(self) -> None:
        """AI: Verify the first statement in the module equals an independently parsed identical statement."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "test.py")
        first = atu.children[0]
        stmt = PythonRstNode.load_from_text("ba(55)")[0]
        assert_that(first, not_(same_instance(stmt)))
        assert_that(first, equal_to(stmt))

    def test_match_exact_pattern(self) -> None:
        """AI: Verify exactly one node in the module equals an exact (non-placeholder) statement pattern."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "test.py")
        stmt = self.pattern_factory.create_statement("ba(55)").node
        result = [node for node in atu if node == stmt]
        assert_that(result, has_length(1))

    def test_match_single_pattern(self) -> None:
        """AI: Verify a single-statement placeholder pattern matches none via equality but matches all statements via is_match."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "test.py")
        match_any = self.pattern_factory.create_statement("$stmt")
        result = [node for node in atu if node == match_any]
        assert_that(result, empty())
        result = [node for node in atu if is_match(node, match_any, {})]
        assert_that(result, has_length(4))

    def test_match_single_call_pattern(self) -> None:
        """AI: Verify a call pattern with a placeholder argument matches no node via plain equality."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "test.py")
        match_call = self.pattern_factory.create("$call($arg)")
        result = [node for node in atu if node == match_call]
        assert_that(result, has_length(0))

    def test_find_all_using_generic_matcher(self) -> None:
        """AI: Verify an exact statement pattern equals only the matching node among the module's siblings."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "test.py")
        simple = self.pattern_factory.create_statement("ca(555)").node
        assert_that(atu[0], is_not(equal_to(simple)))
        assert_that(atu[1], equal_to(simple))
        assert_that(atu[2], is_not(equal_to(simple)))
        assert_that(atu[3], is_not(equal_to(simple)))
        result = [node for node in atu if node == simple]
        assert_that(result, has_length(1))

    def test_slice_call(self) -> None:
        """AI: Verify slicing the module's statement sequence returns the expected number of nodes."""
        atu = self.factory.create_from_text(
            "ba(55)\nna(55)\nna(55)\npa(55)\npa(55)\nba(55)\nna(55)\nna(55)\nna=55",
            "test.py",
        )
        node_slice = atu[0:3]
        assert_that(node_slice, has_length(3))

    def test_property_kind_call(self) -> None:
        """AI: Verify the module node's parser kind is 'Module'."""
        atu = self.factory.create_from_text(
            "ba(55)\nna(55)\nna(55)\npa(55)\npa(55)\nba(55)\nna(55)\nna(55)\nna=55",
            "test.py",
        )
        assert_that(atu.parser_kind, equal_to("Module"))

    def test_property_name_call(self) -> None:
        """AI: Verify the module node's name matches the source file name it was created from."""
        atu = self.factory.create_from_text(
            "ba(55)\nna(55)\nna(55)\npa(55)\npa(55)\nba(55)\nna(55)\nna(55)\nna=55",
            "test.py",
        )
        name = atu.name
        assert_that(name, equal_to("test.py"))
