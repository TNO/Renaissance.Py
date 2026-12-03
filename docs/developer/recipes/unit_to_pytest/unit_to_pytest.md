<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.unit_to_pytest.unit_to_pytest

{ #codemod-recipes-unit-to-pytest-unit-to-pytest }

**Stable ID:** `CODEMOD-RECIPES-UNIT-TO-PYTEST-UNIT-TO-PYTEST`

## Responsibility

Convert a unittest-style test file to pytest style with hamcrest assertions.

## Location

`src/renaissance/recipes/unit_to_pytest/unit_to_pytest.py`

## Public entry points

`renaissance.recipes.unit_to_pytest` exports `UnitToPytest(file)`, a `PythonRefactoring` whose `run()` calls `refactor()`
and then `post_processing()`. `PythonRefactoring.process("UnitToPytest", file)` finds it by its class name.

## Internal structure

`refactor()` makes the file-level, class-level and function-level changes in that order, committing between them; each
change is a method, such as `convert_test_class`, `restructure_module`, `convert_parameterized_test` and `convert_assert`.
Most changes are `replace_stmt` calls with a pattern and its replacement. `post_processing()` repeats its simplifications of
`assert_that` calls until the processor has no changes left.

`restructure_module` moves module-level functions into a class with `convert_function` of the Python ast binding, which adds
the `self` parameter. That import is a known violation, because access to the parameters of a function is missing in the
core.

## Validated by test modules

- `test/unit/recipes/unit_to_pytest/test_unit_to_pytest.py`

## Related concepts

- [Unit to pytest](../../../user/recipes/unit_to_pytest/unit_to_pytest.md)
- [Python refactoring](../../../user/recipes/python_refactoring/python_refactoring.md)
