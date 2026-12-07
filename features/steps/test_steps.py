# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Step definitions for the refactor-python-file BDD feature scenarios."""

from hamcrest import assert_that, calling, not_, raises
from pytest_bdd import given


@given("an AST extracted from that source file without errors")
def step_given_ast_no_errors(context) -> None:
    """AI: Assert diagnostics can be checked without raising an exception."""
    assert_that(
        calling(context.atu.translation_unit.check_diagnostics),
        not_(raises(Exception)),
    )
