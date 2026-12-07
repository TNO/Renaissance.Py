# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Recipe that converts unittest-style test files to pytest style."""

import textwrap
from pathlib import Path
lazy from collections.abc import Sequence

from renaissance.integrations.python.ast.util import convert_function
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.syntax_tree.ast_finder import find_semantic_kind
from renaissance.syntax_tree.match_finder import match_pattern
from renaissance.syntax_tree.semantic_kind import SemanticKind
lazy from renaissance.syntax_tree import PatternMatch
lazy from renaissance.syntax_tree.node_protocol import NodeProtocol


# TODO(FrancescoPezzella): run() leaves broken or non-terminating output for common unittest files.
#  https://github.com/TNO/Renaissance.Py/issues/317
class UnitToPytest(PythonRefactoring):
    """AI: Recipe that converts unittest-style test files to pytest style."""

    def __init__(self, file) -> None:
        """Hide internal administration in the parent class so that this class you only deals with specific refactors."""
        super().__init__(file)
        self.black_list_pattern = "utils_for_test"
        self.white_list_pattern = "test"

    def run(self) -> None:
        """Entry point for converting unittest to pytest."""
        self.refactor()

        self.post_processing()

    def refactor(self) -> None:
        """AI: Apply file-, class-, and function-level unittest-to-pytest conversions."""
        # 1: file level changes
        self.convert_test_class()
        self.restructure_module()
        self.replace_stmt("unittest.main()", "pytest.main()")
        self.replace_stmt("import unittest", "import pytest\nfrom hamcrest import *")
        self.replace_stmt("from parameterized import parameterized", "import pytest\nfrom hamcrest import *")
        self.replace_stmt("from unittest import TestCase,$$symbols", "import pytest\nfrom hamcrest import *")
        # `$$symbols` above also matches no names, so this rewrite would conflict with that one on the same statement.
        # self.replace_stmt("from unittest import TestCase", "import pytest\nfrom hamcrest import *")

        # 2: class level changes
        self.convert_parameterized_test()
        self.convert_test_setup()
        self.commit()

        # 3: function level changes

        self.convert_skip_test()
        self.remove_print()
        self.convert_plain_assert_same_length()
        self.commit()
        self.replace_stmt("assert $stmt, $$msg", "assert_that($stmt, is_(True), $$msg)")
        self.replace_stmt("self.assertTrue($exp,$$msg)", "assert_that($exp, is_(True), $$msg)")
        self.replace_stmt("self.assertFalse($exp, $$msg)", "assert_that($exp, is_(False), $$msg)")

        self.convert_assert("self.assertEqual($exp, $act)", "assert_that($exp, is_($act))")
        self.convert_assert("self.assertGreaterEqual($exp, $act)", "assert_that($exp, greater_than_or_equal_to($act))")
        self.convert_assert("self.assertGreater($exp, $act)", "assert_that($exp, greater_than($act))")
        self.convert_assert("self.assertLesserEqual($exp, $act)", "assert_that($exp, less_than_or_equal_to($act))")
        self.convert_assert("self.assertLesser($exp, $act)", "assert_that($exp, less_than($act))")
        self.convert_assert("self.assertMultiLineEqual($act, $exp)", "assert_that($act, is_($exp))")

        self.replace_stmt("self.assertIn($act, $exp)", "assert_that($exp, contain_string($act))")
        self.replace_stmt("self.assertIsInstance($act, $exp)", "assert_that($act, is_($exp))")
        self.replace_stmt("with self.assertRaises($exc): $call()", "assert_that(calling($call), raises($exc))")

    def post_processing(self) -> None:
        """AI: Repeatedly simplify assert_that(...) expressions until no further changes occur."""
        # 4: improve to more concise asserts
        while self.has_changed():
            self.commit()
            self.replace_stmt("assert_that($exp)", "assert_that($exp, is_(True))")
            self.replace_stmt("assert_that(isinstance($exp, $act))", "assert_that($exp, is_($act))")
            self.replace_stmt("assert_that(len($exp), $act)", "assert_that($exp, has_length($act))")
            self.replace_stmt("assert_that(len($exp) >= 1)", "assert_that($exp, is_not(empty()))")
            self.replace_stmt("assert_that(len($exp) >= 1, is_(True))", "assert_that($exp, is_not(empty()))")
            self.replace_stmt("assert_that(len($exp) == $length)", "assert_that($exp, has_length($length))")
            self.replace_stmt("assert_that($exp == $act)", "assert_that($exp, is_($act), $$msg)")
            self.replace_stmt("assert_that($exp == $act, is_(True), $$msg)", "assert_that($exp, is_($act), $$msg)")
            self.replace_stmt("assert_that(not $stmt, is_(True), $$msg)", "assert_that($stmt, is_(False) ,$$msg)")
            self.replace_stmt("assert_that($stmt, is_not(True), $$msg)", "assert_that($stmt, is_(False) ,$$msg)")
            self.replace_stmt("assert_that(not $stmt)", "assert_that($stmt, is_(False))")
            self.replace_stmt("assert_that($el in $col, is_(True))", "assert_that($col, contains_exactly($el))")
            self.replace_stmt("assert_that($exp, has_length(is_($act)))", "assert_that($exp, has_length($act))")
            self.swap_expected_and_actual()
            self.replace_stmt("assert_that(not $stmt)", "assert_that($stmt, is_(False))")
            self.replace_stmt("assert_that($exp.startswith($act))", "assert_that($exp, starts_with($act))")
            self.remove_duplicate_import("import pytest\nfrom hamcrest import *")
        self.commit()

    def convert_test_class(self) -> None:
        """AI: Rewrite TestCase-derived class headers to drop the unittest base class."""
        test_main: Sequence[NodeProtocol] = self.pattern_factory.create_statements(
            "class $klass($test_class):\n    $$test_cases\n",
        )  # type: ignore[assignment]
        for match in match_pattern(self.root.children, test_main):
            klass = match["$klass"]
            test_class = match["$test_class"]

            if test_class.endswith("TestCase"):
                # class inherit from TestCase (or unittest.TestCase)
                if klass.endswith("Test"):
                    # class name ends with Test, rename by move Test to front
                    repl = match.signature.replace(f"{klass}({test_class}):", f"Test{klass[:-4]}:")
                else:
                    # we assume there are only 2 variant TestExample and ExampleTest
                    repl = match.signature.replace(f"({test_class}):", ":")

                # repl = f'class {match.expansions["$klass"][0]}:\n{raw(match.expansions["$$test_cases"])}'
                self.replace(repl, match.nodes, False, False)

    def convert_test_setup(self) -> None:
        """AI: Convert a setUp method into a pytest autouse fixture named setup."""
        setup_function = self.pattern_factory.create_statements("def setUp(self): $$stmts")
        for match in match_pattern(self.body, setup_function):
            # add decorator to the setup dunction and convert to snake case
            repl = f"@pytest.fixture(autouse=True)\n{match.signature}".replace(" setUp(self)", " setup(self)")
            self.replace(repl, match.nodes, False, False)

    def convert_assert(self, pattern, replacement) -> None:
        """AI: Replace calls matching pattern with replacement, swapping expected/actual arguments as needed."""
        pat = self.pattern_factory.create_statements(pattern)
        for match in match_pattern(self.root.children, pat):
            repl = replacement
            if self.is_swapped(match):
                exp = match["$act"]
                act = match["$exp"]
            else:  # original is wrong
                act = match["$act"]
                exp = match["$exp"]
            repl = repl.replace("$exp", exp).replace("$act", act)
            self.replace(repl, match.nodes, False, False)

    def is_swapped(self, match: PatternMatch) -> bool:
        """AI: Return whether $exp and $act appear swapped in the match (i.e. $exp is a literal)."""
        return match.expansions["$exp"][0].semantic_kind is SemanticKind.LITERAL

    def convert_parameterized_test(self) -> None:
        """AI: Convert @parameterized.expand-decorated test functions into @pytest.mark.parametrize."""
        for returns in ("", " -> $ret"):
            unittest = self.pattern_factory.create_statements(
                textwrap.dedent(f"""
                @parameterized.expand($$parameters)
                @$$decorator
                def $fun($$args, *$$varg){returns}:
                    $$stmts
                """),
            )
            for match in match_pattern(self.root.children, unittest):
                self._convert_parameterized_match(match)

    def _convert_parameterized_match(self, match: PatternMatch) -> None:
        fun = match.nodes[0]
        names: list[str] = [arg.node.arg for arg in match.expansions["$$args"]]
        names = [name for name in names if name != "self"]
        if varg := match.expansions["$$varg"]:
            names.append(f"*{varg[0].signature}")
        quoted = [f'"{name}"' for name in names]
        # A single name stays a string; multiple names become a tuple (Ruff PT006).
        args = quoted[0] if len(quoted) == 1 else f"({', '.join(quoted)})"
        repl = fun.signature
        if "    def " in repl:
            repl = repl.replace("@parameterized.expand(", f"    @pytest.mark.parametrize({args},")
            repl = repl.replace("@unittest.skip(", "@pytest.mark.skip(")
            repl = textwrap.dedent(repl)
        else:
            repl = repl.replace("@parameterized.expand(", f"@pytest.mark.parametrize({args},")
            repl = repl.replace("@unittest.skip(", "@pytest.mark.skip(")

        self.replace(repl, fun, False, False)

    def remove_print(self) -> None:
        """AI: Remove print(...) statements, or their containing block if it's the only statement."""
        print_msg = self.pattern_factory.create_statements("print($$msg)")  # type: ignore[assignment]
        for match in match_pattern(self.root.children, print_msg):
            if len(match.nodes[0].parent.parent.body) == 1:
                self.remove([match.nodes[0].parent.parent], False, False)
            else:
                self.remove(match.nodes, False, False)

    def convert_plain_assert_same_length(self) -> None:
        """AI: Replace a manual length-check assert with an assert_that(...) has_length assertion."""
        for comparison in ("$exp == $var", "$var == $exp"):
            pattern: Sequence[NodeProtocol] = self.pattern_factory.create_statements(
                f'$var: int = len($real)\nassert {comparison}, "$var = " + str($var)',
            )
            for match in match_pattern(self.body, pattern):
                repl = 'assert_that($real, has_length($exp), f"length of $real = {len($real)}")'
                real = match["$real"]
                repl = repl.replace("$exp", match["$exp"]).replace("$real", real)
                self.replace(repl, match.nodes, False, False)

    def convert_skip_test(self) -> None:
        """AI: Replace unittest.skip attribute references with pytest.mark.skip."""
        nodes = find_semantic_kind(self.root, SemanticKind.ATTRIBUTE)
        for node in nodes:
            if node.signature == "unittest.skip":
                self.replace("pytest.mark.skip", node, False, False)

    def swap_expected_and_actual(self) -> None:
        """AI: Swap the $exp and $act arguments of assert_that(...) calls when they appear reversed."""
        pattern: Sequence[NodeProtocol] = self.pattern_factory.create_statements("assert_that($exp, is_($act))")  # type: ignore[assignment]
        for match in match_pattern(self.root.children, pattern):
            if self.is_swapped(match):
                repl = "assert_that($act, is_($exp))"
                act = match["$act"]
                exp = match["$exp"]
                repl = repl.replace("$exp", exp).replace("$act", act)
                self.replace(repl, match.nodes, False, False)

    def restructure_module(self) -> None:
        """AI: Move module-level functions into a test class, creating one if none exists."""
        funs = [stmt for stmt in self.body if stmt.semantic_kind is SemanticKind.FUNCTION]
        test_classes = [stmt for stmt in self.body if stmt.semantic_kind is SemanticKind.CLASS and stmt.name.startswith("Test")]
        if len(funs) == 0:
            return
        if len(test_classes) == 0:
            # file does not contain any test class,  create a new class and add function in class
            cls = f"class {self.convert_file_to_test_class()}:\n"
            for fun in funs:
                # TODO(FrancescoPezzella): textwrap.indent also indents the lines inside a multi-line string, changing its value.
                #  https://github.com/TNO/Renaissance.Py/issues/283
                cls += textwrap.indent(convert_function(fun), "    ")
                self.remove([fun])
            self.insert_before(cls, funs[0])
        else:
            # one or more class in file, add function as member of the last class in file
            for fun in funs:
                # assuming the class comes first
                meth = convert_function(fun)
                self.insert_after(meth, test_classes[-1].body[-1])
                self.remove(fun)
        self.commit()
        for fun in funs:
            # also change the calling signature of those functions in case they are not test cases
            function_call = [self.pattern_factory.create_expression(f"{fun.name}($$args)")]
            for call in match_pattern(self.root.children, function_call):
                sig = call.nodes[0].signature
                self.replace(f"self.{sig}", call.nodes, False, False)
        self.commit()

    def convert_file_to_test_class(self):
        """AI: Derive a PascalCase Test-prefixed class name from the file's stem."""
        path = Path(self.filename)
        stem = path.stem
        parts = stem.split("_")
        if parts[-1].lower() == "test":
            parts = parts[:-1]
        name = "".join(word.capitalize() for word in parts)
        return name if name.startswith("Test") else f"Test{name}"

    def remove_duplicate_import(self, import_str) -> None:
        """AI: Remove duplicate occurrences of the given import statement, keeping the first and last."""
        import_stmt: Sequence[NodeProtocol] = self.pattern_factory.create_statements(import_str)  # type: ignore[assignment]
        # type: ignore[assignment]
        duplicate_imports = match_pattern(self.body, import_stmt)

        for match in duplicate_imports[1:-1]:
            self.remove(match.nodes, False, False)
