<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Unit to pytest

{ #concept-recipes-unit-to-pytest }

**Stable ID:** `CONCEPT-RECIPES-UNIT-TO-PYTEST`

## Purpose

Describe the recipe that converts unittest-style test files to pytest style.

## Scope

One Python test file whose name contains `test`, except the files whose name contains `utils_for_test`.

## Definition

- `UnitToPytest(file)` is a `PythonRefactoring`; `run()` converts the file and then simplifies the assertions it wrote.
- The conversion drops the `TestCase` base class and moves `Test` to the front of a class name that ends with it, moves
  module-level functions into a test class, turns `setUp` into an autouse fixture, `@parameterized.expand` into
  `@pytest.mark.parametrize`, `unittest.skip` into `pytest.mark.skip`, and the `self.assert...` calls and plain asserts into
  hamcrest `assert_that` calls. It removes `print` calls and replaces the unittest imports with pytest and hamcrest.
- The simplification repeats until nothing changes: it rewrites `assert_that` calls into more specific matchers and puts the
  literal on the expected side.

## Invariants / guarantees

None yet: `run()` leaves broken or non-terminating output for common unittest files; the tests mark these cases as
expected failures.

## Extension points

None.

## Non-goals

Test frameworks other than unittest; assertion libraries other than hamcrest.

## Related features

- [Transformation workflows](../../features/transformation_workflows.md)

## Related tests

`test/unit/recipes/unit_to_pytest/` and the BDD scenario `test/features/convert_unit_to_pytest.feature`.

## Related code

`src/renaissance/recipes/unit_to_pytest/`

## API

::: renaissance.recipes.unit_to_pytest
    options:
      heading_level: 3
