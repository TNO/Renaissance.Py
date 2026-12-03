# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for concrete (LST-level) pattern matching against tree-sitter-parsed Python code."""

import pytest
from hamcrest import assert_that, empty, has_length, is_, is_not
lazy import tree_sitter_python

from renaissance.core.match import is_match, match_pattern
from renaissance.parser_bindings.tree_sitter.adapter import TreeSitterAdapter
from renaissance.parser_bindings.tree_sitter.factory import TreeSitterPatternFactory
from test.unit.shared.utils_for_tests import is_match_tree


class TestConcretePatternMatcher:
    """AI: Tests concrete (LST-level) pattern matching against tree-sitter-parsed Python code."""

    @pytest.mark.parametrize(
        ("code_txt", "pattern_txt"),
        [
            ("def foo(): pass", "def foo(): pass"),
            ("if x:  print(x)", "if x:  $body"),
            ("for i in range(10): print(i)", "for $i in $iter: $body"),
            ("while True: pass", "while $cond: $body"),
            ("try: pass\nexcept Exception: pass", "try: $b\nexcept Exception: $b"),
            ("class A: pass", "class $C: $body"),
            ("with open('x') as f: pass", "with $ctx as $var: $body"),
            ("assert x", "assert $cond"),
            ("return x", "return $value"),
            ("lambda x: x", "lambda $arg: $body"),
            ("a = b", "$lhs = $rhs"),
            ("a += b", "$lhs += $rhs"),
            ("x and y", "$left and $right"),
            ("not x", "not $expr"),
            ("x if y else z", "$t if $cond else $f"),
            ("f(x)", "$func($arg)"),
            ("[x for x in y]", "[$x for $x in $y]"),
            ("x in y", "$x in $y"),
            ("import os", "import $mod"),
            ("import os\nx=5", "import $mod $stmt"),
        ],
    )
    def test_python_pattern(self, code_txt: str, pattern_txt: str) -> None:
        """AI: Verify a variety of Python constructs match their corresponding pattern with placeholders."""
        adapter = TreeSitterAdapter(tree_sitter_python)
        factory = TreeSitterPatternFactory(adapter)
        pattern = factory.create_statements(pattern_txt)
        code = factory.create_statements(code_txt)
        matches = match_pattern(code, pattern, recursive=False)
        assert_that(matches, has_length(1), f"{code_txt=} {pattern_txt=}")

    def test_is_match_python_patterns(self) -> None:
        """AI: Verify each try/except sub-statement matches its corresponding placeholder pattern node."""
        adapter = TreeSitterAdapter(tree_sitter_python)
        interface = TreeSitterPatternFactory(adapter)
        c = interface.create_statement("try: pass\nexcept Exception: pass")
        p = interface.create_statement("try: $b\nexcept Exception: $b")
        assert_that(is_match(c.children[0], p.children[0], {}), is_(True))
        assert_that(is_match(c.children[1], p.children[1], {}), is_(True))
        assert_that(is_match(c.children[2], p.children[2], {}), is_(True))
        assert_that(is_match(c.children[3], p.children[3], {}), is_(True))

    def test_is_match_python_patterns_tree(self) -> None:
        """AI: Verify is_match_tree confirms a matching try/except node sequence against its pattern."""
        adapter = TreeSitterAdapter(tree_sitter_python)
        interface = TreeSitterPatternFactory(adapter)
        c = interface.create_statement("try: pass\nexcept Exception: pass")
        p = interface.create_statement("try: $b\nexcept Exception: $b")
        assert_that(is_match_tree(c.children, p.children, {}), is_(True))

    def test_is_match_python_patterns_1(self) -> None:
        """AI: Verify an if-statement matches its placeholder pattern via is_match and match_pattern."""
        adapter = TreeSitterAdapter(tree_sitter_python)
        interface = TreeSitterPatternFactory(adapter)
        c = interface.create_statement("if x:  print(x)")
        p = interface.create_statement("if x:  $body")
        assert_that(is_match(c, p), is_(True))
        assert_that(match_pattern([c], [p]), is_not(empty()))

    def test_is_match(self) -> None:
        """AI: Verify an identical function definition pattern matches itself."""
        adapter = TreeSitterAdapter(tree_sitter_python)
        interface = TreeSitterPatternFactory(adapter)
        c = interface.create_statement("def foo(): pass")
        p = interface.create_statement("def foo(): pass")
        assert_that(is_match(c, p), is_(True))


# def test_python_patterns_tree_1(self):
#     adapter = TreeSitterAdapter(tspython)
#     interface = TsPatternFactory(adapter)
#     cc = interface.create_statements("if x:  print(x)")
#     pp = interface.create_statements("if x:  $body")
#     assert is_match_tree(cc, pp, {})
