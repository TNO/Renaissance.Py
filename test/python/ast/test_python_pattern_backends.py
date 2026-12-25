# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests that a pattern matches the same code, with the same captures, on both Python backends."""

import pytest
from hamcrest import assert_that, calling, contains_string, empty, equal_to, has_length, raises

from python.ast.backends import NODE_TYPES, captured_code, find_matches, on_both_backends
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.ast_rewriter import ASTRewriter
from renaissance.syntax_tree.match_finder import match_pattern
lazy from python.ast.backends import PythonNodeType

STARRED_IS_AN_EXPRESSION = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="On ast, `*a` is an expression like any other, so `$x` matches it, see #503."
)
DECORATORS_ARE_ONE_NODE = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="On ast, a decorator pattern stands for the whole list of decorators, see #506."
)
PLACEHOLDER_OF_TWO_KINDS = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="On ast, `$f` is a statement in one place and an expression in the other, see #400."
)
CAPTURE_IS_ONE_RANGE = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="The rewriter takes all code from the first to the last node of a `$$` capture, see #510."
)
TABS_ARE_NOT_INDENTATION = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="The rewriter counts only spaces as indentation, see #517."
)
CALL_PATTERN = "f($$args, **$$kws)"
CALL_WITH_KEYWORD_BETWEEN = "f(1, flag=True, *rest)\n"
GENERIC_FUNCTION_PATTERN = "def $f[$t]($s: $t): $$b"


def _captures(node_type: PythonNodeType, pattern: str, code: str) -> list[dict[str, list[str]]]:
    """Return, for each match of pattern in code, the code that each placeholder captures."""
    return [captured_code(match) for match in find_matches(node_type, pattern, code)]


def _with_capture_replaced(node_type: PythonNodeType, pattern: str, placeholder: str, code: str, changed_name: str | None = None) -> str:
    """Return code after replacing what placeholder captures in the first match of pattern with `new`.

    The first use of changed_name, if given, is replaced too.
    """
    root = node_type.load_from_text(code)
    pattern_factory = PythonPatternFactory(PythonFactory(node_type))
    patterns = pattern_factory.create_statements(pattern)
    rewriter = ASTRewriter(root)
    if changed_name:
        changed = match_pattern(root.children, [pattern_factory.create_expression(changed_name)])[0]
        rewriter.replace("changed", changed, include_whitespace=False)
    rewriter.replace("new", match_pattern(root.children, patterns)[0].expansions[placeholder], include_whitespace=False)
    return rewriter.apply_to_string()


@on_both_backends
class TestPatternOnBothBackends:
    """Tests that a pattern matches the same code, with the same captures, on both Python backends."""

    @pytest.mark.parametrize(
        ("pattern", "code", "captures"),
        [
            pytest.param("$x", "a = 1\n", {"$x": ["a = 1"]}, id="statement"),
            pytest.param("return $x", "return a\n", {"$x": ["a"]}, id="expression"),
            pytest.param("$x = 1", "a = 1  # c\n", {"$x": ["a"]}, id="assignment-target"),
            pytest.param("f($a)", "f(1)\n", {"$a": ["1"]}, id="argument"),
            pytest.param("f($$a)", "f()\n", {"$$a": []}, id="no-arguments"),
            pytest.param("f($$a)", "f(1, 2)\n", {"$$a": ["1", "2"]}, id="arguments"),
            pytest.param("f($a, $$b)", "f(1, 2, 3)\n", {"$a": ["1"], "$$b": ["2", "3"]}, id="first-and-other-arguments"),
            pytest.param("f($$a, $b, 3)", "f(1, 2, 3)\n", {"$$a": ["1"], "$b": ["2"]}, id="other-arguments-first"),
            pytest.param("f($$a, g($b), 3)", "f(g(1), g(2), 3)\n", {"$$a": ["g(1)"], "$b": ["2"]}, id="nested-after-a-match"),
            pytest.param("f($$a, g($b, 3))", "f(g(1, 2), g(4, 3))\n", {"$$a": ["g(1, 2)"], "$b": ["4"]}, id="nested-after-a-mismatch"),
            pytest.param("$x = 1\nf($x)", "a = 1\nf(a)\n", {"$x": ["a"]}, id="target-and-its-use"),
            pytest.param("f($$a, g($$a))", "f(1, g(1))\n", {"$$a": ["1"]}, id="same-arguments-in-a-nested-call"),
            pytest.param("f('ab')", "f('a' 'b')\n", {}, id="concatenated-string"),
            pytest.param("f('a' 'bc')", "f('ab' 'c')\n", {}, id="string-concatenated-elsewhere"),
            pytest.param("f($x, $x)", "f('ab', 'a' 'b')\n", {"$x": ["'ab'"]}, id="repeated-concatenated-string"),
            pytest.param("b[$$i]", "b[a,]\n", {"$$i": ["a,"]}, id="tuple-index"),
            pytest.param("f(**$$kws)", "f(k=1)\n", {"$$kws": ["k=1"]}, id="named-argument"),
            pytest.param("f(**$$kws)", "f(k=1, **d)\n", {"$$kws": ["k=1", "**d"]}, id="named-and-unpacked-argument"),
            pytest.param("[$$e]", "[1, 2]\n", {"$$e": ["1", "2"]}, id="list-elements"),
            pytest.param("x[$i]", "x[1]\n", {"$i": ["1"]}, id="index"),
            pytest.param("import $$n", "import a, b as c\n", {"$$n": ["a", "b as c"]}, id="imported-names"),
            pytest.param("if x:\n    $$b", "if x:\n    a\n    b\n", {"$$b": ["a", "b"]}, id="indented-body"),
            pytest.param("if x:\n    $$b", "if x: a\n", {"$$b": ["a"]}, id="one-line-body"),
            pytest.param("if x: a\nelse:\n    $$b", "if x: a\n", {"$$b": []}, id="absent-else"),
            pytest.param("if x: a\nelse:\n    $$b", "if x: a\nelse:\n    b\n    c\n", {"$$b": ["b", "c"]}, id="else"),
            pytest.param("if x: a\nelse:\n    $$b", "if x: a\nelif y: b\n", {"$$b": ["elif y: b"]}, id="elif"),
            pytest.param("def f($p): pass", "def f(a: int): pass\n", {"$p": ["a: int"]}, id="annotated-parameter"),
            pytest.param("def f($p=$d): pass", "def f(a=1): pass\n", {"$p": ["a"], "$d": ["1"]}, id="written-default"),
            pytest.param("def f($p=$d): pass", "def f(a: int = 1): pass\n", {"$p": ["a: int"], "$d": ["1"]}, id="annotation-and-default"),
            pytest.param("def f(*$p): pass", "def f(*a): pass\n", {"$p": ["a"]}, id="written-star-of-a-parameter"),
            pytest.param("f(*$a)", "f(*a)\n", {"$a": ["a"]}, id="written-star-of-an-argument"),
            pytest.param("def f($$p): pass", "def f(a, b): pass\n", {"$$p": ["a", "b"]}, id="parameters"),
            pytest.param("class A($$b): pass", "class A(B, C): pass\n", {"$$b": ["B", "C"]}, id="base-classes"),
            pytest.param(
                GENERIC_FUNCTION_PATTERN,
                "def f[T](x: T): pass\n",
                {"$f": ["f"], "$t": ["T"], "$s": ["x"], "$$b": ["pass"]},
                id="type-parameter-and-its-use",
            ),
        ],
    )
    def test_placeholder_captures_the_code_it_stands_for(
        self,
        node_type: PythonNodeType,
        pattern: str,
        code: str,
        captures: dict[str, list[str]],
    ) -> None:
        """A pattern matches once, and each placeholder captures the code of the whole node or nodes at its place."""
        assert_that(_captures(node_type, pattern, code), equal_to([captures]))

    @pytest.mark.parametrize(
        ("pattern", "code"),
        [
            pytest.param("print(1)", "print(2)\n", id="other-value"),
            pytest.param("f($a)", "f(1, 2)\n", id="too-many-arguments"),
            pytest.param("f($a)", "f(k=1)\n", id="keyword-argument"),
            pytest.param("def f($p): pass", "def f(a, b): pass\n", id="too-many-parameters"),
            pytest.param("def f($p): pass", "def f(a=1): pass\n", id="parameter-with-a-default"),
            pytest.param("def f($p): pass", "def f(*a): pass\n", id="starred-parameter"),
            pytest.param("def f($p): pass", "def f(**a): pass\n", id="double-starred-parameter"),
            pytest.param("f($$a, g($$a))", "f(1, g(2))\n", id="other-arguments-in-a-nested-call"),
            pytest.param("f($$a, g($$a), h($$a))", "f(1, g(2), h(1))\n", id="other-arguments-in-one-of-the-nested-calls"),
            pytest.param("f('a' f'b')", "f('a' f'c')\n", id="concatenated-f-string"),
            pytest.param("f($a, $a)", "f(1, 2)\n", id="repeated-placeholder"),
            pytest.param("if x:\n    $$b", "if x:\n    a\nelse:\n    b\n", id="else-block"),
            pytest.param(GENERIC_FUNCTION_PATTERN, "def f[T](x: int): pass\n", id="annotation-is-another-type"),
        ],
    )
    def test_pattern_does_not_match_other_code(self, node_type: PythonNodeType, pattern: str, code: str) -> None:
        """A pattern does not match code that differs outside its placeholders, or that fills one placeholder with different code."""
        assert_that(find_matches(node_type, pattern, code), empty())

    @pytest.mark.parametrize(
        ("code", "expected_count"),
        [
            pytest.param("def f(): pass\n", 0, id="none"),
            pytest.param("@a\ndef f(): pass\n", 1, id="one"),
            pytest.param("@a\n@b(1)\ndef f(): pass\n", 2, id="several"),
        ],
    )
    def test_placeholder_captures_every_decorator(self, node_type: PythonNodeType, code: str, expected_count: int) -> None:
        """`@$$d` matches a function whatever its number of decorators, and captures each one."""
        matches = find_matches(node_type, "@$$d\ndef f(): pass", code)
        assert_that(matches, has_length(1))
        assert_that(captured_code(matches[0])["$$d"], has_length(expected_count))

    def test_decorator_pattern_matches_the_decorator(self, node_type: PythonNodeType) -> None:
        """A pattern made with create_decorators matches a decorator and captures its argument."""
        pattern = PythonPatternFactory(PythonFactory(node_type)).create_decorators("@d($x)")
        matches = match_pattern(node_type.load_from_text("@d(1)\ndef f(): pass\n").children, [pattern])
        assert_that(matches, has_length(1))
        assert_that(captured_code(matches[0]), equal_to({"$x": ["1"]}))


@pytest.mark.parametrize("node_type", [pytest.param(PythonRstNode, marks=STARRED_IS_AN_EXPRESSION), PythonCstNode])
@pytest.mark.parametrize(
    ("pattern", "code"),
    [
        pytest.param("f($x)", "f(*a)\n", id="argument"),
        pytest.param("[$x]", "[*a]\n", id="list-element"),
        pytest.param("b[$x]", "b[*a]\n", id="index"),
    ],
)
def test_single_placeholder_does_not_match_a_starred_item(node_type: PythonNodeType, pattern: str, code: str) -> None:
    """A `$` placeholder does not match an item with a `*`, which is valid in fewer places than the item itself."""
    assert_that(find_matches(node_type, pattern, code), empty())


@on_both_backends
@pytest.mark.parametrize(
    ("pattern", "placeholder", "code", "expected_code"),
    [
        pytest.param("from $m import $n", "$m", "from ..a import b\n", "from new import b\n", id="relative-module"),
        pytest.param("def f($p=$d): pass", "$p", "def f(a: int = 1): pass\n", "def f(new = 1): pass\n", id="parameter-with-a-default"),
        pytest.param("def f(*$$v): pass", "$$v", "def f(*a: int): pass\n", "def f(*new): pass\n", id="starred-parameter"),
    ],
)
def test_captured_part_of_a_node_can_be_replaced(
    node_type: PythonNodeType, pattern: str, placeholder: str, code: str, expected_code: str
) -> None:
    """A capture that is a part of a node, such as a parameter without its default, has the position of that part."""
    assert_that(_with_capture_replaced(node_type, pattern, placeholder, code), equal_to(expected_code))


@pytest.mark.parametrize(
    ("node_type", "code", "pattern", "replacement", "expected_code"),
    [
        *(
            pytest.param(
                node_type,
                "def f(a: old = 1): pass\n",
                "def f($p=$d): pass",
                "def g($p): pass",
                "def g(a: new): pass\n",
                id=f"annotation-{node_type.__name__}",
            )
            for node_type in NODE_TYPES
        ),
        # On ast, the module of an import has no nodes inside it.
        pytest.param(PythonCstNode, "from a.old import b\n", "from $m import $n", "import $m", "import a.new\n", id="module"),
        pytest.param(
            PythonCstNode, "from ..old import b\n", "from $m import $n", "from $m import c", "from ..new import c\n", id="relative-module"
        ),
    ],
)
def test_change_inside_a_capture_is_in_the_replacement_text(
    node_type: PythonNodeType, code: str, pattern: str, replacement: str, expected_code: str
) -> None:
    """A placeholder in a replacement text gives its captured code with the changes that were made inside it."""
    root = node_type.load_from_text(code)
    pattern_factory = PythonPatternFactory(PythonFactory(node_type))
    rewriter = ASTRewriter(root)
    rewriter.replace("new", match_pattern(root.children, [pattern_factory.create_expression("old")])[0], include_whitespace=False)
    rewriter.replace(replacement, match_pattern(root.children, pattern_factory.create_statements(pattern))[0], include_whitespace=False)
    assert_that(rewriter.apply_to_string(), equal_to(expected_code))


def test_change_inside_a_replaced_capture_is_ignored() -> None:
    """Replacing a captured module and a name inside it is no conflict: the replacement of the module hides the other."""
    rewritten = _with_capture_replaced(PythonCstNode, "from $m import $n", "$m", "from a.old import b\n", changed_name="old")
    assert_that(rewritten, equal_to("from new import b\n"))


@CAPTURE_IS_ONE_RANGE
@on_both_backends
@pytest.mark.parametrize(
    ("pattern", "replacement", "code", "expected_code"),
    [
        pytest.param(
            "def f($$p=$$d): pass", "def g($$p): pass", "def f(a=1, b=2): pass\n", "def g(a, b): pass\n", id="default-between-parameters"
        ),
        pytest.param(CALL_PATTERN, "g($$args)", CALL_WITH_KEYWORD_BETWEEN, "g(1, *rest)\n", id="keyword-between-arguments"),
    ],
)
def test_replacement_text_has_only_the_captured_nodes(
    node_type: PythonNodeType, pattern: str, replacement: str, code: str, expected_code: str
) -> None:
    """A `$$` placeholder in a replacement text gives the nodes it captured, without the code between them that it did not."""
    root = node_type.load_from_text(code)
    patterns = PythonPatternFactory(PythonFactory(node_type)).create_statements(pattern)
    rewriter = ASTRewriter(root)
    rewriter.replace(replacement, match_pattern(root.children, patterns)[0], include_whitespace=False)
    assert_that(rewriter.apply_to_string(), equal_to(expected_code))


@on_both_backends
@pytest.mark.parametrize("indentation", [pytest.param("    ", id="spaces"), pytest.param("\t", id="tab", marks=TABS_ARE_NOT_INDENTATION)])
def test_statements_that_replace_their_block_are_dedented(node_type: PythonNodeType, indentation: str) -> None:
    """The statements of a block that take the place of the block get its indentation, whether they were indented with spaces or a tab."""
    root = node_type.load_from_text(f"if X:\n{indentation}a\n{indentation}b\n")
    patterns = PythonPatternFactory(PythonFactory(node_type)).create_statements("if X:\n    $$body")
    rewriter = ASTRewriter(root)
    rewriter.replace("$$body", match_pattern(root.children, patterns)[0])
    assert_that(rewriter.apply_to_string(), equal_to("a\nb\n"))


@CAPTURE_IS_ONE_RANGE
@on_both_backends
def test_replacing_a_capture_keeps_the_code_between_its_nodes(node_type: PythonNodeType) -> None:
    """Replacing the positional arguments of a call keeps a keyword argument that is written between them."""
    rewritten = _with_capture_replaced(node_type, CALL_PATTERN, "$$args", CALL_WITH_KEYWORD_BETWEEN)
    assert_that(rewritten, contains_string("flag=True"))


@pytest.mark.parametrize("node_type", [pytest.param(PythonRstNode, marks=PLACEHOLDER_OF_TWO_KINDS), PythonCstNode])
def test_repeated_placeholder_is_a_statement_and_an_expression(node_type: PythonNodeType) -> None:
    """A placeholder that is a whole statement in one place and an expression in another matches the same code in both."""
    assert_that(_captures(node_type, "$f; var = $f", "foo(); var = foo()\n"), equal_to([{"$f": ["foo()"]}]))


@pytest.mark.parametrize("node_type", [pytest.param(PythonRstNode, marks=DECORATORS_ARE_ONE_NODE), PythonCstNode])
def test_decorator_pattern_matches_one_of_several_decorators(node_type: PythonNodeType) -> None:
    """A pattern for one decorator matches that decorator of a function that has another one too."""
    pattern = PythonPatternFactory(PythonFactory(node_type)).create_decorators("@a")
    matches = match_pattern(node_type.load_from_text("@a\n@b\ndef f(): pass\n").children, [pattern])
    assert_that([node.signature.strip() for match in matches for node in match.nodes], equal_to(["@a"]))


def test_several_decorators_are_no_pattern_on_the_cst_backend() -> None:
    """A PythonCstNode tree has no node for a list of decorators, so create_decorators rejects more than one."""
    pattern_factory = PythonPatternFactory(PythonFactory(PythonCstNode))
    assert_that(calling(pattern_factory.create_decorators).with_args("@a\n@b"), raises(ValueError, "one decorator"))
