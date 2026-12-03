# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for Step/run_steps."""

import pytest
from hamcrest import assert_that, equal_to
lazy from pytest_mock import MockerFixture

from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.step_runner import Step, run_steps


class TestRunSteps:
    """See module docstring."""

    def test_collects_each_steps_result_under_its_own_label_in_order(self, mocker: MockerFixture) -> None:
        """AI: Verify run_steps returns each step's result keyed by its label, preserving step order."""
        recipe = mocker.Mock(spec=PythonRefactoring)
        steps = [
            Step("first", recipe, lambda: {"A": "fixed"}),
            Step("second", recipe, lambda: {"B": "unsafe"}),
        ]

        result = run_steps(steps)

        assert_that(result, equal_to({"first": {"A": "fixed"}, "second": {"B": "unsafe"}}))
        assert_that(list(result.keys()), equal_to(["first", "second"]))

    @pytest.mark.parametrize(
        ("action_result", "expect_commit"),
        [
            ({"A": "fixed"}, True),
            ({"A": "unsafe"}, False),
            ({}, False),
            ({"A": "fixed", "B": "unsafe"}, True),
        ],
    )
    def test_commits_only_when_a_step_fixed_something(
        self,
        mocker: MockerFixture,
        *,
        action_result: dict[str, str],
        expect_commit: bool,
    ) -> None:
        """AI: Verify a step's recipe is committed only when its action reports at least one "fixed" result."""
        recipe = mocker.Mock(spec=PythonRefactoring)
        action = mocker.Mock(return_value=action_result)

        run_steps([Step("only", recipe, action)])

        assert_that(recipe.commit.called, equal_to(expect_commit))
