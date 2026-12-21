# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the RST-based Python AST node implementation."""

import ast
import textwrap
from pathlib import Path

import hypothesmith
import libcst
import pytest
from hamcrest import (
    assert_that,
    contains_string,
    empty,
    equal_to,
    has_key,
    has_length,
    has_properties,
    has_property,
    not_,
    same_instance,
)
from hypothesis import HealthCheck, given, settings

import targets
from node_matchers import structurally_equal_to
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import RST_NODE_COMPARER, PythonRstNode
from renaissance.syntax_tree import ASTShower
from renaissance.syntax_tree.semantic_kind import SemanticKind
from renaissance.utils.ast_utils import traverse
from utils_for_tests import reject_unsupported_code


class TestPythonRstNode:
    """AI: Tests for the RST-based Python AST node implementation."""

    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        """AI: Build the shared Python factory, sample AST, and pattern factory used by the RST node tests."""
        self.factory = PythonFactory(PythonRstNode)
        self.atu = self.factory.create_from_text("a = 0", "all.py")
        # create a pattern factory atu is passed to the pattern factory for use of all # includes, #defines and declarations
        self.pattern_factory = PythonPatternFactory(self.factory)

    def test_type_alias(self) -> None:
        """AI: Verify a type-alias statement parses with parser kind 'TypeAlias'."""
        it = self.factory.create_from_text("type UserId = int", "context.py")
        assert_that(it.children[0].parser_kind, equal_to("TypeAlias"))

    def test_exposes_parser_and_semantic_kinds(self) -> None:
        """AI: Verify a function definition's nodes expose the expected parser and semantic kinds for function, parameter, and name."""
        root = self.factory.create_from_text("def f(value):\n    return value\n")
        function = root.children[0]
        parameter = function.children[1].children[1].children[0]
        returned_name = function.children[2].children[0].children[0]

        assert function.parser_kind == "FunctionDef"
        assert function.semantic_kind is SemanticKind.FUNCTION
        assert parameter.semantic_kind is SemanticKind.PARAMETER
        assert returned_name.semantic_kind is SemanticKind.NAME

    def test_unknown_python_kind_keeps_parser_name(self) -> None:
        """AI: Verify a set literal keeps its parser kind 'Set' while its semantic kind falls back to NODE."""
        root = self.factory.create_from_text("x = {1, 2}")
        set_node = root.children[0].children[1]

        assert set_node.parser_kind == "Set"
        assert set_node.semantic_kind is SemanticKind.NODE

    def test_slice(self) -> None:
        """AI: Verify a subscript slice expression's second child has parser kind 'Slice'."""
        it = self.pattern_factory.create_expression("items[1:2:3]")
        assert_that(it.children[1].parser_kind, equal_to("Slice"))

    @pytest.mark.parametrize(
        ("left", "right"),
        [
            pytest.param("x", "x", id="same-variable"),
            pytest.param("x", "x  # comment", id="same-variable-with-trailing-comment"),
            pytest.param("a + b", "(a + # comment\n b)", id="same-sum-with-parentheses-and-comment"),
            pytest.param("f()", "f()", id="same-call-without-arguments"),
            pytest.param("f(1)", "f(1)", id="same-call-with-one-argument"),
            pytest.param("f(1, 2)", "f(1, 2)", id="same-call-with-two-arguments"),
            pytest.param("f(1, 2)", "f(1, # comment\n 2)", id="same-call-with-comment-between-arguments"),
        ],
    )
    def test_comparer_finds_equal_structure_equal(self, left: str, right: str) -> None:
        """Verify the comparer finds expressions with the same names and children equal, ignoring comments and parentheses."""
        left_node = PythonRstNode.load_from_text(left).children[0].children[0]
        right_node = PythonRstNode.load_from_text(right).children[0].children[0]

        assert_that(right_node, structurally_equal_to(left_node, RST_NODE_COMPARER))

    @pytest.mark.parametrize(
        ("left", "right"),
        [
            pytest.param("x", "y", id="different-variable"),
            pytest.param("f", "f()", id="variable-versus-call"),
            pytest.param("f(1)", "g(1)", id="different-callee"),
            pytest.param("f(1)", "f(1, 2)", id="right-has-extra-argument"),
            pytest.param("f(1, 2)", "f(1)", id="left-has-extra-argument"),
        ],
    )
    def test_comparer_finds_different_structure_different(self, left: str, right: str) -> None:
        """Verify the comparer compares names and complete child lists in either direction."""
        left_node = PythonRstNode.load_from_text(left).children[0].children[0]
        right_node = PythonRstNode.load_from_text(right).children[0].children[0]

        assert_that(right_node, not_(structurally_equal_to(left_node, RST_NODE_COMPARER)))

    def test_named_expr(self) -> None:
        """AI: Verify a walrus-operator condition in an if-statement parses with parser kind 'NamedExpr'."""
        it = self.pattern_factory.create_statement("if n:= len(items): pass")
        assert_that(it.children[0].parser_kind, equal_to("NamedExpr"))

    def test_named_expr_simple(self) -> None:
        """AI: Verify a bare walrus-operator expression parses with parser kind 'NamedExpr'."""
        it = self.pattern_factory.create_statement("(n:= 3)")
        assert_that(it.children[0].parser_kind, equal_to("NamedExpr"))

    # why not ""?
    def test_starred(self) -> None:
        """AI: Verify a starred-unpacking assignment target parses with parser kind 'Starred'."""
        it = self.pattern_factory.create_statement("*x =[1,2]")
        assert_that(it.children[0].children[0].parser_kind, equal_to("Starred"))

    def test_formatted_value(self) -> None:
        """AI: Verify an f-string's embedded expression parses with parser kind 'FormattedValue'."""
        it = self.pattern_factory.create_expression('f"{one}two"')
        assert_that(it.children[0].parser_kind, equal_to("FormattedValue"))

    def test_except_handler(self) -> None:
        """AI: Verify a try/except statement's except clause parses with parser kind 'ExceptHandler'."""
        it = self.pattern_factory.create_statement("try: pass\nexcept NameError:pass")
        assert_that(it.children[1].children[0].parser_kind, equal_to("ExceptHandler"))

    def test_match_stmt(self) -> None:
        """AI: Verify a match-case statement with sequence unpacking parses with the expected nested parser kinds."""
        sample_code = (
            'match data:\n  case [first, *rest]: return f"List with first element {first} and {len(rest)} more items"\n  case _: pass'
        )
        stmt = self.pattern_factory.create_statement(sample_code)
        assert_that(stmt.parser_kind, equal_to("Match"))
        assert_that(stmt.children[1].children[0].parser_kind, equal_to("match_case"))
        assert_that(stmt.children[1].children[0].children[0].children[1].parser_kind, equal_to("MatchStar"))
        assert_that(stmt.children[1].children[0].children[0].children[0].parser_kind, equal_to("MatchAs"))

    def test_show_call(self) -> None:
        """AI: Verify a statement node exposes correct offset, length, filename, and shared translation unit."""
        atu = self.factory.create_from_text("ba(55)\nca(555)\nlo(4444)\nna=55", "apple.py")
        second_stmt = atu.children[1]
        assert_that(second_stmt.offset, equal_to(7))
        assert_that(second_stmt.length, equal_to(7))
        assert_that(second_stmt.filename, equal_to("apple.py"))
        assert_that(atu.translation_unit, same_instance(second_stmt.translation_unit))

    def test_crlf_line_endings_keep_signatures(self) -> None:
        """Verify a statement after a CRLF line ending has its own source text as signature."""
        atu = PythonRstNode.load_from_text("x = 1\r\ny = x\r\n")
        assert_that([statement.signature for statement in atu.children], equal_to(["x = 1", "y = x"]))

    def test_attribute_signature_has_at(self) -> None:
        """AI: Verify a decorated function's decorator node signature includes the leading @ syntax."""
        src = self.pattern_factory.create_statement("@TUAT\ndef ba(): pass")
        ASTShower.show_node(src)
        attr = src.children[3].children[0]
        assert_that(attr.signature, equal_to("@TUAT"))

    def test_node_family(self) -> None:
        """AI: Verify a method node exposes its name, sibling methods, parent class, and children count."""
        src = PythonRstNode.load_from_text(
            textwrap.dedent("""
import you
from other import dog
class Parent:
    def previous_me():
        pass
    def mememe(a55,a66,a77,a88,a99):
        l(a55)
        l(a66)
        l(a77)
        l(a88)
    def next_me():
        pass
    """),
        )
        #          module  class     body        fun memem
        me = src.children[-1].children[3].children[1]
        assert_that(
            me,
            has_properties(
                name="mememe",
                preceding_sibling=has_property("name", "previous_me"),
                next_sibling=has_property("name", "next_me"),
                parent=has_property("parent", has_property("name", "Parent")),
            ),
        )
        assert_that(me.children[2].children, has_length(4))

    @pytest.mark.skip("don't use ast comment parser")
    def test_load_file_with_ignored_types(self) -> None:
        """AI: Verify loading source with a '# type: ignore' comment records it in the AST's type_ignores."""
        atu = PythonRstNode.load_from_text("x = 1 # type: ignore", "bogus.py")
        assert_that(atu.translation_unit.atu.type_ignores, has_length(1))

    def test_load_file(self) -> None:
        """AI: Verify loading a demo Python file from disk produces no type_ignores."""
        atu = PythonRstNode.load(Path(targets.__file__).parent / "demo.py")
        assert_that(atu.translation_unit.atu.type_ignores, empty())

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param('x = "“quoted”"\n', id="undecodable-in-cp1252"),
            pytest.param('x = "café"\n', id="two-byte-character"),
            pytest.param('x = "\U0001f600"\n', id="four-byte-character"),
        ],
    )
    def test_load_file_decodes_utf8(self, tmp_path: Path, source: str) -> None:
        """Verify load reads the file as UTF-8, whatever the locale's default encoding is."""
        path = tmp_path / "utf8.py"
        path.write_bytes(source.encode())

        atu = PythonRstNode.load(path)

        assert_that(atu.signature, equal_to(source))

    def test_load_invalid_file(self) -> None:
        """AI: Verify loading a syntactically invalid Python file raises an IndentationError."""
        with pytest.raises(IndentationError, match="unexpected indent"):
            PythonRstNode.load(Path(targets.__file__).parent / "invalid.py")

    def test_ann_fun_to_str2(self) -> None:
        """AI: Verify a decorated function's offset and signature reflect the leading decorator text."""
        ann_fun = textwrap.dedent("""
    @parameterized.expand(Factories.extend(['$x;$y;']))
    def test(_):
        atu = factory.create_from_text(TestStatements.SIMPLE_CPP, "test.c")

        matches = match_pattern( func_body.children,patterns)

        self.assert_matches( expected_dicts_per_match,matches)
        """)
        it = PythonRstNode.load_from_text(ann_fun).body[-1]
        assert_that(it.offset, equal_to(1))
        assert_that(it.signature, contains_string("@parameterized.expand"))

    # @pytest.mark.skip("it was working before")
    def test_ann_fun_to_str(self) -> None:
        """AI: Verify a decorated function's signature round-trips back to the original source text."""
        ann_fun = textwrap.dedent("""
        @parameterized.expand(Factories.extend(['$x;$y;']))
        def test(_):
            atu = factory.create_from_text(TestStatements.SIMPLE_CPP, "test.c")

            matches = match_pattern( func_body.children,patterns)

            self.assert_matches( expected_dicts_per_match,matches)
            """)
        it = PythonRstNode.load_from_text(ann_fun).body[-1]

        assert_that("\n" + it.signature + "\n", equal_to(ann_fun))

    @pytest.mark.hypothesisslow
    @given(code=hypothesmith.from_node(libcst.BaseStatement))
    @settings(max_examples=50, suppress_health_check=list(HealthCheck))
    def test_from_cst_returns_statement(self, code: str) -> None:
        """AI: Verify creating a node from arbitrary hypothesis-generated code yields a non-NODE-kind child."""
        reject_unsupported_code(code)
        factory = PythonFactory(PythonRstNode)
        node = factory.create_from_text(code)
        print(f"testing {code=} with PythonRstNode")
        assert_that(node.children[0].semantic_kind, not_(same_instance(SemanticKind.NODE)), f"{code=}")

    def test_corner_case(self) -> None:
        """AI: Verify a class name made of exotic unicode characters yields a non-NODE-kind child."""
        factory = PythonFactory(PythonRstNode)
        node = factory.create_from_text("class ŻP𭻊鲖ÉØ_ąň𣑗: pass\n")
        assert_that(node.children[0].semantic_kind, not_(same_instance(SemanticKind.NODE)))

    @pytest.mark.parametrize(
        "code",
        [
            "type Alias = int\n",
            "type Alias[T] = list[T]\n",
        ],
    )
    def test_type_alias_statement_is_classified(self, code: str) -> None:
        """Verify a PEP 695 type alias statement is classified as a statement rather than an unclassified node."""
        node = PythonRstNode.load_from_text(code)
        assert_that(node[0].semantic_kind, equal_to(SemanticKind.STATEMENT))

    @pytest.mark.parametrize(
        ("code", "expected_kind"),
        [
            ("for a, (b, c) in x():\n    pass\n", "For"),
            ("for (a, b), c in x():\n    pass\n", "For"),
            ("async def f():\n    async for a, (b, c) in x():\n        pass\n", "AsyncFor"),
        ],
    )
    def test_nested_tuple_unpacking_for_target(self, code: str, expected_kind: str, capsys: pytest.CaptureFixture[str]) -> None:
        """AI: Verify nested-tuple for-loop targets parse without AttributeError and produce the expected kind."""
        root = PythonRstNode.load_from_text(code)

        assert expected_kind in [c.parser_kind for c in traverse(root)]
        assert "has no attribute" not in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("code", "expected_kind"),
        [
            ("global x\n", "Global"),
            ("global x, y\n", "Global"),
            ("def f():\n    def g():\n        nonlocal x\n", "Nonlocal"),
        ],
    )
    def test_global_nonlocal_names_not_dropped(self, code: str, expected_kind: str, capsys: pytest.CaptureFixture[str]) -> None:
        """AI: Verify global/nonlocal statements keep their names without raising AttributeError."""
        root = PythonRstNode.load_from_text(code)

        assert expected_kind in [c.parser_kind for c in traverse(root)]
        assert "has no attribute" not in capsys.readouterr().out

    @pytest.mark.parametrize(
        ("code", "expected_signature", "expected_module", "expected_level"),
        [
            pytest.param("from a.b import c\n", "a.b", "a.b", 0, id="absolute"),
            pytest.param("from . import x\n", ".", None, 1, id="dot_only"),
            pytest.param("from ..m import y\n", "..m", "m", 2, id="two_dots"),
            pytest.param("from ...a.b import c\n", "...a.b", "a.b", 3, id="ellipsis_token"),
            pytest.param("lazy from ..m import y\n", "..m", "m", 2, id="lazy"),
            pytest.param("def f():\n    from .m import y\n", ".m", "m", 1, id="indented"),
            pytest.param("from .m import (\n    y,\n)\n", ".m", "m", 1, id="multi_line"),
            pytest.param("def f():\n    from .m import (\n        y,\n    )\n", ".m", "m", 1, id="indented_multi_line"),
            pytest.param("from .é import x\n", ".é", "é", 1, id="non_ascii"),
        ],
    )
    def test_import_from_module_is_one_node(
        self,
        code: str,
        expected_signature: str,
        expected_module: str | None,
        expected_level: int,
    ) -> None:
        """Verify the module of a `from` import, leading dots included, is the import's first child, with its own text."""
        import_from = next(node for node in traverse(PythonRstNode.load_from_text(code)) if node.parser_kind == "ImportFrom")
        module = import_from.children[0]

        assert_that(module.parser_kind, equal_to("ImportFromModule"))
        assert_that(module.signature, equal_to(expected_signature))
        assert_that(module.properties, equal_to({"module": expected_module, "level": expected_level}))
        assert_that(import_from.properties, not_(has_key("module")))
        assert_that(import_from.properties, not_(has_key("level")))

    @pytest.mark.parametrize(
        ("code", "expected_module", "expected_level"),
        [
            pytest.param("from a.b import c\n", "a.b", 0, id="absolute"),
            pytest.param("from ..m import y\n", "m", 2, id="relative"),
        ],
    )
    def test_import_from_module_without_translation_unit(self, code: str, expected_module: str, expected_level: int) -> None:
        """Verify a `from` import in a tree built from an `ast` node alone keeps its ImportFromModule child."""
        root = PythonRstNode(ast.parse(code))

        assert_that([child.parser_kind for child in root.children], equal_to(["ImportFrom"]))
        module = root.children[0].children[0]
        assert_that(module.parser_kind, equal_to("ImportFromModule"))
        assert_that(module.properties, equal_to({"module": expected_module, "level": expected_level}))

    @pytest.mark.parametrize(
        ("code", "expected_signature", "expected_offset"),
        [
            pytest.param("def f[T](x):\n    pass\n", "[T]", 5, id="function"),
            pytest.param("async def f[T](x):\n    pass\n", "[T]", 11, id="async_function"),
            pytest.param("class C[T]:\n    pass\n", "[T]", 7, id="class"),
            pytest.param("type A[T] = list[T]\n", "[T]", 6, id="type_alias"),
            pytest.param("def f[T, U](x):\n    pass\n", "[T, U]", 5, id="two_parameters"),
            pytest.param("def f[T: list[int]](x):\n    pass\n", "[T: list[int]]", 5, id="bound_with_brackets"),
            pytest.param("def f[\n    T,\n](x):\n    pass\n", "[\n    T,\n]", 5, id="multi_line"),
            pytest.param("@d[int]\ndef f[T](x):\n    pass\n", "[T]", 13, id="decorated"),
            pytest.param("class C:\n    def f[T](self):\n        pass\n", "[T]", 18, id="method"),
            pytest.param("x = 'é'\ndef f[T](x):\n    pass\n", "[T]", 14, id="non_ascii"),
        ],
    )
    def test_type_parameters_have_the_position_of_their_brackets(self, code: str, expected_signature: str, expected_offset: int) -> None:
        """Verify the list of type parameters of a definition spans its brackets, with their source text and byte offset."""
        root = PythonRstNode.load_from_text(code)
        type_parameters = next(node for node in traverse(root) if node.name == "type_params" and node.children)

        assert_that(type_parameters.signature, equal_to(expected_signature))
        assert_that(type_parameters.offset, equal_to(expected_offset))

    @pytest.mark.parametrize(
        "code",
        [
            pytest.param("def f(x):\n    pass\n", id="function"),
            pytest.param("class C:\n    pass\n", id="class"),
        ],
    )
    def test_type_parameters_without_brackets_have_no_position(self, code: str) -> None:
        """Verify the empty list of type parameters of a definition without brackets keeps offset and length 0."""
        type_parameters = next(node for node in traverse(PythonRstNode.load_from_text(code)) if node.name == "type_params")

        assert_that(type_parameters.offset, equal_to(0))
        assert_that(type_parameters.length, equal_to(0))

    def test_node_without_translation_unit_has_no_references(self) -> None:
        """Verify a node built from an `ast` node alone has no references in either direction."""
        function = PythonRstNode(ast.parse("def f():\n    g()\n")).children[0]

        assert_that(function.references, empty())
        assert_that(function.referenced_by, empty())

    @pytest.mark.xfail(
        reason="PythonRstNode does not inherit from ASTNode, so get_ancestor() is not available on it",
        strict=True,
    )
    def test_get_ancestor_finds_enclosing_function(self) -> None:
        """get_ancestor() walks up .parent to find the nearest FunctionDef."""
        root = PythonRstNode.load_from_text("def f():\n    x = 1\n")
        target = root.children[0].children[0]
        ancestor = target.get_ancestor("FunctionDef")
        assert ancestor is not None
        assert ancestor.parser_kind == "FunctionDef"
