# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the CST-based Python AST node implementation."""

import textwrap
from pathlib import Path

import pytest
from hamcrest import (
    assert_that,
    contains_string,
    equal_to,
    has_length,
    has_properties,
    has_property,
    instance_of,
    not_none,
)
from libcst import ParserSyntaxError

import targets
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.syntax_tree import ASTShower
from renaissance.syntax_tree.ast_finder import find_nodes


class TestPythonCstNode:
    """AI: Tests for the CST-based Python AST node implementation."""

    @pytest.fixture(autouse=True)
    def setup(self) -> None:
        """AI: Build the CST-backed Python factory, sample AST, and pattern factory used by the CST node tests."""
        self.factory = PythonFactory(PythonCstNode)
        self.atu = self.factory.create_from_text("a = 0", "all.py")
        # create a pattern factory atu is passed to the pattern factory for use of all # includes, #defines and declarations
        self.pattern_factory = PythonPatternFactory(self.factory)

    def test_slice(self) -> None:
        """AI: Verify a subscript slice expression's children expose the expected CST parser kinds in order."""
        it = self.pattern_factory.create_expression("items[1:2:3]").node

        assert_that(it.children[0].parser_kind, equal_to("Name"))
        assert_that(it.children[1].parser_kind, equal_to("SimpleWhitespace"))
        assert_that(it.children[2].parser_kind, equal_to("LeftSquareBracket"))
        assert_that(it.children[3].parser_kind, equal_to("SubscriptElement"))
        assert_that(it.children[4].parser_kind, equal_to("RightSquareBracket"))

    def test_attribute_signature_has_at(self) -> None:
        """AI: Verify a decorated function's decorator node signature includes the leading @ syntax."""
        src = self.pattern_factory.create_statement("@TUAT\ndef ba(): pass")
        ASTShower.show_node(src)
        attr = src.node.children[0]
        assert_that(attr.signature, equal_to("@TUAT\n"))

    def test_node_family(self) -> None:
        """AI: Verify a method node exposes its name, sibling methods, parent class, and children count."""
        src = PythonCstNode.load_from_text(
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
            "nav.py",
        )
        #          module  class     body        fun memem
        me = src.children[-1].children[5].children[1]
        assert_that(
            me,
            has_properties(
                name="mememe",
                preceding_sibling=has_property("name", "previous_me"),
                next_sibling=has_property("name", "next_me"),
                parent=has_property("parent", has_property("name", "Parent")),
            ),
        )
        # all children are mashed together
        assert_that(me.children, has_length(8))

    def test_load_file_with_ignored_types(self) -> None:
        """AI: Verify loading source with a '# type: ignore' comment still produces a valid translation unit."""
        atu = PythonCstNode.load_from_text("x = 1 # type: ignore", "bogus.py")
        assert_that(atu.translation_unit, not_none())

    def test_load_file(self) -> None:
        """AI: Verify loading a demo Python file from disk produces a valid node."""
        atu = PythonCstNode.load(Path(targets.__file__).parent / "demo.py")
        assert_that(atu, not_none())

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

        atu = PythonCstNode.load(path)

        assert_that(atu.signature, equal_to(source))

    def test_load_invalid_file(self) -> None:
        """AI: Verify loading a syntactically invalid Python file raises a ParserSyntaxError."""
        with pytest.raises(ParserSyntaxError, match="Syntax Error"):
            PythonCstNode.load(Path(targets.__file__).parent / "invalid.py")

    def test_ann_fun_to_str2(self) -> None:
        """AI: Verify a decorated function's offset and signature reflect the leading decorator text."""
        ann_fun = textwrap.dedent("""
    @parameterized.expand(Factories.extend(['$x;$y;']))
    def test(_):
        atu = factory.create_from_text(TestStatements.SIMPLE_CPP, "test.c")

        matches = match_pattern( func_body.children,patterns)

        self.assert_matches( expected_dicts_per_match,matches)
        """)
        it = PythonCstNode.load_from_text(ann_fun, "fun.py").children[-1]
        assert_that(it.offset, equal_to(1))
        assert_that(it.signature, contains_string("@parameterized.expand"))

    def test_ann_fun_to_str(self) -> None:
        """AI: Verify a decorated function's signature includes the function definition text."""
        ann_fun = textwrap.dedent("""
    @parameterized.expand(Factories.extend(['$x;$y;']))
    def test(_):
        atu = factory.create_from_text(TestStatements.SIMPLE_CPP, "test.c")

        matches = match_pattern( func_body.children,patterns)

        self.assert_matches( expected_dicts_per_match,matches)
        """)
        it = PythonCstNode.load_from_text(ann_fun, "fun.py").children[-1]
        assert_that(it.signature, contains_string("def test"))


class _SubclassNode(PythonCstNode):
    """A PythonCstNode subclass that adds nothing."""


@pytest.mark.parametrize(
    "source",
    [
        "a = 0\n",
        "class A:\n    def f(self): pass\n    def g(self): pass\n",
        "@decorator\ndef f(x):\n    return x + 1\n",
        "items = [n * 2 for n in range(10) if n % 3]\n",
    ],
)
def test_load_builds_every_node_from_the_subclass(source: str, tmp_path: Path) -> None:
    """Verify a subclass's load yields a tree whose nodes, roots, parents and siblings are all of that subclass."""
    file = tmp_path / "module.py"
    file.write_text(source, newline="\n")
    pending: list[PythonCstNode] = [_SubclassNode.load(file)]
    while pending:
        node = pending.pop()
        for related in (node, node.root, node.parent, node.next_sibling, node.preceding_sibling):
            if related is not None:
                assert_that(related, instance_of(_SubclassNode))
        pending.extend(node.children)


def _first_of_kind(code: str, parser_kind: str) -> PythonCstNode:
    """Return the first node with parser_kind in the tree of code."""
    nodes = find_nodes(PythonCstNode.load_from_text(code), lambda node: node.parser_kind == parser_kind)
    return next(node for node in nodes if isinstance(node, PythonCstNode))


class TestPythonCstNodeDescription:
    """Tests for the properties and the name of a PythonCstNode."""

    @pytest.mark.parametrize(
        ("code", "parser_kind", "properties"),
        [
            pytest.param("pass", "Pass", {}, id="no-value"),
            pytest.param("a", "Name", {"value": "a"}, id="name"),
            pytest.param("16", "Integer", {"value": 16}, id="integer"),
            pytest.param("0x10", "Integer", {"value": 16}, id="hexadecimal-integer"),
            pytest.param("1.5", "Float", {"value": 1.5}, id="float"),
            pytest.param("2j", "Imaginary", {"value": 2j}, id="imaginary-number"),
            pytest.param("'a'", "SimpleString", {"value": "a"}, id="single-quoted-string"),
            pytest.param('"a"', "SimpleString", {"value": "a"}, id="double-quoted-string"),
            pytest.param("b'a'", "SimpleString", {"value": b"a"}, id="bytes"),
            pytest.param("'a' 'b'", "SimpleString", {"value": "ab"}, id="concatenated-string"),
            pytest.param("'a' f'b'", "ConcatenatedString", {}, id="concatenated-f-string"),
            pytest.param("f'a'", "FormattedString", {"prefix": "f"}, id="f-string"),
            pytest.param("rf'a'", "FormattedString", {"prefix": "rf"}, id="raw-f-string"),
            pytest.param("rt'a'", "TemplatedString", {"prefix": "rt"}, id="raw-t-string"),
            pytest.param(r"f'\n'", "FormattedStringText", {"value": r"\n"}, id="escape-in-f-string"),
            pytest.param("f'a'", "FormattedStringText", {"value": "a"}, id="text-in-f-string"),
            pytest.param("f'{a!r}'", "FormattedStringExpression", {"conversion": "r"}, id="conversion-in-f-string"),
            pytest.param("f'{ (a) = }'", "FormattedStringExpression", {"conversion": None, "text": " (a) = "}, id="debug-in-f-string"),
            pytest.param("t'{ a }'", "TemplatedStringExpression", {"conversion": None, "text": " a "}, id="expression-in-t-string"),
            pytest.param("t'{ a = }'", "TemplatedStringExpression", {"conversion": None, "text": " a = "}, id="debug-in-t-string"),
            pytest.param("f(a)", "Arg", {"star": ""}, id="argument"),
            pytest.param("f(*a)", "Arg", {"star": "*"}, id="unpacked-argument"),
            pytest.param("def f(**a): pass", "Param", {"star": "**"}, id="keyword-parameters"),
            pytest.param("a[*b]", "Index", {"star": "*"}, id="unpacked-index"),
            pytest.param("a  # b", "Comment", {}, id="comment"),
        ],
    )
    def test_properties_hold_the_values_in_the_code(self, code: str, parser_kind: str, properties: dict[str, object]) -> None:
        """The properties hold the values a node has itself, without its layout."""
        assert_that(_first_of_kind(code, parser_kind).properties, equal_to(properties))

    @pytest.mark.parametrize(
        ("code", "parser_kind", "name"),
        [
            pytest.param("pass", "Pass", "", id="no-name"),
            pytest.param("a", "Name", "a", id="name"),
            pytest.param("class A: pass", "ClassDef", "A", id="class"),
            pytest.param("def f(): pass", "FunctionDef", "f", id="function"),
            pytest.param("def f(a=1): pass", "Param", "a", id="parameter"),
            pytest.param("def f[T: int](): pass", "TypeVar", "T", id="type-variable"),
            pytest.param("def f[*Ts](): pass", "TypeVarTuple", "Ts", id="type-variable-tuple"),
            pytest.param("def f[**P](): pass", "ParamSpec", "P", id="parameter-specification"),
            pytest.param("type A = int", "TypeAlias", "A", id="type-alias"),
            pytest.param("import a.b", "ImportAlias", "", id="dotted-import"),
        ],
    )
    def test_name_is_the_identifier_of_the_node(self, code: str, parser_kind: str, name: str) -> None:
        """The name is the identifier a node consists of or declares, or an empty string."""
        assert_that(_first_of_kind(code, parser_kind).name, equal_to(name))


@pytest.mark.parametrize(
    ("code", "parser_kind", "signature"),
    [
        pytest.param("f(a, b)", "Arg", "a", id="argument"),
        pytest.param("def f(a, b): pass", "Param", "a", id="parameter"),
        pytest.param("def f(*, a): pass", "ParamStar", "*", id="keyword-only-marker"),
        pytest.param("def f(a, /, b): pass", "ParamSlash", "/", id="positional-only-marker"),
    ],
)
def test_the_code_of_a_list_item_ends_before_its_comma(code: str, parser_kind: str, signature: str) -> None:
    """The signature of an item in a list is its own code, without the comma after it."""
    assert_that(_first_of_kind(code, parser_kind).signature, equal_to(signature))


@pytest.mark.parametrize(
    ("code", "parameter"),
    [
        pytest.param("def f(a): pass", "a", id="name"),
        pytest.param("def f(a: int, b): pass", "a: int", id="annotation"),
        pytest.param("def f(a=1, b=2): pass", "a=1", id="default"),
        pytest.param("lambda a=1: a", "a=1", id="lambda"),
        pytest.param("def f(*a: int): pass", "*a: int", id="variadic"),
        pytest.param("def f(é: 'é'): pass", "é: 'é'", id="non-ascii"),
        pytest.param("def f(a: int = (1, 2) , b=2): pass", "a: int = (1, 2)", id="default-in-brackets"),
        pytest.param("def f(\n    a: int = 1  # one\n): pass", "a: int = 1", id="comment-after-it"),
        pytest.param("class C:\n    def f(a=(\n        1\n    ), b=2): pass", "a=(\n        1\n    )", id="indented-default"),
        pytest.param("class C:\n    def f(a: (\n        int\n    )): pass", "a: (\n        int\n    )", id="indented-annotation"),
    ],
)
def test_a_parameter_ends_after_its_annotation_and_default(code: str, parameter: str) -> None:
    """The position of a parameter covers its annotation and default, but not the comma, space or comment after it."""
    node = _first_of_kind(code, "Param")
    assert_that(code.encode()[node.offset : node.end_offset].decode(), equal_to(parameter))


def test_comments_around_a_statement_are_in_the_tree() -> None:
    """The comment line above a statement and the comment after it are nodes of the tree, in source order."""
    module = PythonCstNode.load_from_text("# above\nx = 1  # after\n")
    comments = find_nodes(module, lambda node: node.parser_kind == "Comment")
    assert_that([comment.signature for comment in comments], equal_to(["# above", "# after"]))
