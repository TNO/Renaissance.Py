# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests that a pattern matches the same code, with the same captures, on both Python backends."""

lazy from collections.abc import Sequence

import pytest
from hamcrest import assert_that, calling, empty, equal_to, has_length, raises

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.syntax_tree.match_finder import PatternMatch

STARRED_IS_AN_EXPRESSION = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="On ast, `*a` is an expression like any other, so `$x` matches it, see #503."
)
DECORATORS_ARE_ONE_NODE = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="On ast, a decorator pattern stands for the whole list of decorators, see #506."
)
KEYWORDS_AND_DOTS_NOT_CAPTURED = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="On libcst, `**$$kws` matches only `**` arguments, and `$m` no dots before a module name."
)
GENERIC_FUNCTION_PATTERN = "def $f[$t]($s: $t): $$b"


def _find(node_type: type[PythonRstNode | PythonCstNode], pattern: str, code: str) -> Sequence[PatternMatch]:
    """Return the matches of pattern in the statements of code, both parsed into nodes of node_type."""
    patterns = PythonPatternFactory(PythonFactory(node_type)).create_statements(pattern)
    return match_pattern(node_type.load_from_text(code).children, patterns)


def _captures(node_type: type[PythonRstNode | PythonCstNode], pattern: str, code: str) -> list[dict[str, list[str]]]:
    """Return, for each match of pattern in code, the code that each placeholder captures."""
    return [
        {name: [node.signature for node in nodes] for name, nodes in match.expansions.items()} for match in _find(node_type, pattern, code)
    ]


@pytest.mark.parametrize("node_type", [PythonRstNode, PythonCstNode])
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
            pytest.param("[$$e]", "[1, 2]\n", {"$$e": ["1", "2"]}, id="list-elements"),
            pytest.param("x[$i]", "x[1]\n", {"$i": ["1"]}, id="index"),
            pytest.param("import $$n", "import a, b as c\n", {"$$n": ["a", "b as c"]}, id="imported-names"),
            pytest.param("if x:\n    $$b", "if x:\n    a\n    b\n", {"$$b": ["a", "b"]}, id="indented-body"),
            pytest.param("if x:\n    $$b", "if x: a\n", {"$$b": ["a"]}, id="one-line-body"),
            pytest.param("def f($p): pass", "def f(a: int): pass\n", {"$p": ["a: int"]}, id="annotated-parameter"),
            pytest.param("def f($p=$d): pass", "def f(a=1): pass\n", {"$p": ["a"], "$d": ["1"]}, id="written-default"),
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
        node_type: type[PythonRstNode | PythonCstNode],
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
    def test_pattern_does_not_match_other_code(self, node_type: type[PythonRstNode | PythonCstNode], pattern: str, code: str) -> None:
        """A pattern does not match code that differs outside its placeholders, or that fills one placeholder with different code."""
        assert_that(_find(node_type, pattern, code), empty())

    def test_decorator_pattern_matches_the_decorator(self, node_type: type[PythonRstNode | PythonCstNode]) -> None:
        """A pattern made with create_decorators matches a decorator and captures its argument."""
        pattern = PythonPatternFactory(PythonFactory(node_type)).create_decorators("@d($x)")
        matches = match_pattern(node_type.load_from_text("@d(1)\ndef f(): pass\n").children, [pattern])
        assert_that(matches, has_length(1))
        assert_that([node.signature for node in matches[0].expansions["$x"]], equal_to(["1"]))


@pytest.mark.parametrize("node_type", [pytest.param(PythonRstNode, marks=STARRED_IS_AN_EXPRESSION), PythonCstNode])
@pytest.mark.parametrize(
    ("pattern", "code"),
    [
        pytest.param("f($x)", "f(*a)\n", id="argument"),
        pytest.param("[$x]", "[*a]\n", id="list-element"),
        pytest.param("b[$x]", "b[*a]\n", id="index"),
    ],
)
def test_single_placeholder_does_not_match_a_starred_item(node_type: type[PythonRstNode | PythonCstNode], pattern: str, code: str) -> None:
    """A `$` placeholder does not match an item with a `*`, which is valid in fewer places than the item itself."""
    assert_that(_find(node_type, pattern, code), empty())


@pytest.mark.parametrize("node_type", [PythonRstNode, pytest.param(PythonCstNode, marks=KEYWORDS_AND_DOTS_NOT_CAPTURED)])
@pytest.mark.parametrize(
    ("pattern", "code", "captures"),
    [
        pytest.param("f(**$$kws)", "f(k=1)\n", {"$$kws": ["k=1"]}, id="named-argument"),
        pytest.param("f(**$$kws)", "f(k=1, **d)\n", {"$$kws": ["k=1", "**d"]}, id="named-and-unpacked-argument"),
        pytest.param("f($$args, **$$kws)", "f(1, k=1)\n", {"$$args": ["1"], "$$kws": ["k=1"]}, id="positional-and-named-argument"),
        pytest.param("from $m import $n", "from ..a import b\n", {"$m": ["..a"], "$n": ["b"]}, id="relative-import"),
    ],
)
def test_placeholder_captures_keyword_arguments_and_relative_modules(
    node_type: type[PythonRstNode | PythonCstNode], pattern: str, code: str, captures: dict[str, list[str]]
) -> None:
    """`**$$kws` captures named and unpacked keyword arguments, and `$m` a module with the dots before it."""
    assert_that(_captures(node_type, pattern, code), equal_to([captures]))


@pytest.mark.parametrize("node_type", [pytest.param(PythonRstNode, marks=DECORATORS_ARE_ONE_NODE), PythonCstNode])
def test_decorator_pattern_matches_one_of_several_decorators(node_type: type[PythonRstNode | PythonCstNode]) -> None:
    """A pattern for one decorator matches that decorator of a function that has another one too."""
    pattern = PythonPatternFactory(PythonFactory(node_type)).create_decorators("@a")
    matches = match_pattern(node_type.load_from_text("@a\n@b\ndef f(): pass\n").children, [pattern])
    assert_that([node.signature.strip() for match in matches for node in match.nodes], equal_to(["@a"]))


def test_several_decorators_are_no_pattern_on_the_cst_backend() -> None:
    """A PythonCstNode tree has no node for a list of decorators, so create_decorators rejects more than one."""
    pattern_factory = PythonPatternFactory(PythonFactory(PythonCstNode))
    assert_that(calling(pattern_factory.create_decorators).with_args("@a\n@b"), raises(ValueError, "one decorator"))
