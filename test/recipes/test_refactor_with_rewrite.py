# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for PythonRefactoring's rewrite-based refactoring support."""

import textwrap
from pathlib import Path

import pytest
from hamcrest import assert_that, equal_to
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.recipes.python_refactoring import PythonRefactoring


class TestRefactorWithRewrite:
    """AI: Tests for PythonRefactoring's rewrite-based refactoring support."""

    def _create(self, mocker: MockerFixture, text) -> PythonRefactoring:
        code = textwrap.dedent(text)
        mocker.patch(
            "renaissance.integrations.python.ast.factory.PythonFactory.create",
            return_value=PythonRstNode.load_from_text(code),
        )
        subject = PythonRefactoring(Path("x.py"))
        subject.in_memory = True
        return subject

    @pytest.mark.skip("comment are not correctly calculated")
    def test_refactor_with_comment_and_spaces(self, mocker: MockerFixture) -> None:
        """AI: Verify rewrite-based refactoring preserves kept comments while removing others (comment placement TBD)."""
        refactoring = self._create(
            mocker,
            textwrap.dedent("""
        def test_functions(self):
            # with comments to remove
            with TAUT.TestDoubles(emrwxtl=FakeEMRWxTL(None)):
                # comments to remove
                log = TAUT.Logger()
                # comments to keep
                test_log_id = DDXA.Object('a')
                # comments in between
                test_log = emrwxtl.create_test_log(test_log_id)

                file_id = DDXA.Object('b')

                # comments and space in between

                file_name = DDXA.Object('c')
                test_log, version_mismatch = emrwxtl.retrieve_test_log(
        file_id, test_log_id, file_name)
                emrwxtl.store_test_log(file_id, test_log)
                # end comments to keep"""),
        )
        with_stmts = refactoring.pattern_factory.create_statements(
            "with TAUT.TestDoubles(emrwxtl=FakeEMRWxTL(None)):\n  log = TAUT.Logger()\n  $$stmt",
        )
        refactoring.in_memory = True
        for match in refactoring.find_match(with_stmts):
            refactoring.replace(match["$$stmt"], match.nodes, True, True)

        refactoring.commit()
        assert_that(
            refactoring.apply_to_string(),
            equal_to("""
        def test_functions(self):
                # comments to keep
                test_log_id = DDXA.Object('a')
                test_log = emrwxtl.create_test_log(test_log_id)

                file_id = DDXA.Object('b')
                file_name = DDXA.Object('c')
                test_log, version_mismatch = emrwxtl.retrieve_test_log(file_id, test_log_id, file_name)
                emrwxtl.store_test_log(file_id, test_log)
                # end comments to keep"""),
        )

    def test_refactor_replace_multi_placeholder(self, mocker: MockerFixture) -> None:
        """Test case showing a replacement of a multi placeholder that matches a non-empty list of AST nodes in the code."""
        refactoring = self._create(mocker, "def f(a):\n    f(2, 0)")
        function_call = refactoring.pattern_factory.create_expression("f($$params, 0)")
        refactoring.in_memory = True
        for match in refactoring.find_match([function_call]):
            refactoring.replace("1", match.expansions["$$params"])
        refactoring.commit()
        assert_that(refactoring.apply_to_string(), equal_to("def f(a):\n    f(1, 0)"))

    @pytest.mark.skip("empty array can't be detected")
    def test_refactor_replace_multi_placeholder_empty(self, mocker: MockerFixture) -> None:
        """Test case showing a replacement of a multi placeholder that matches an empty list of AST nodes in the code."""
        # TODO: is this the behaviour we want?
        # Can $$params be empty and a comma absent, while present in the pattern.
        refactoring = self._create(mocker, "def f(a):\n    f(0)")
        function_call = refactoring.pattern_factory.create_expression("f($$params, 0)")
        refactoring.in_memory = True
        for match in refactoring.find_match([function_call]):
            refactoring.replace("1, ", match.expansions["$$params"])
        refactoring.commit()
        assert_that(refactoring.apply_to_string(), equal_to("def f(a):\n    f(1, 0)"))

    # TODO: make test case with a find and replacement pattern
    # find:  "f($$params, 0)"
    # replace: "f(1, $$params, 0)"
    # With $$params empty, we should get "f(1, 0)" so one comma only!
