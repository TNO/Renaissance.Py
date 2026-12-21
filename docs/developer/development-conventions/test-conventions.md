<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Test conventions

These conventions apply to the tests in `test/` and the feature tests in `features/`.

## What to test

- A test must be able to fail, and asserts the intended behaviour rather than the current output.
  A test that exposes a known bug is a strict `xfail`, not a weaker assertion.
- Test the interaction of a feature with the features it is combined with, for example a recipe with other recipes,
  or a change to the core with the parsers that use it.
- Test a third-party package only when:
    1. Renaissance.Py relies on behaviour of the package that its documentation does not describe; or
    1. the test signals that a bug in the package is fixed, so that a follow-up action becomes possible,
       such as removing a workaround from Renaissance.Py.
- Do not duplicate tests.

## Organisation

- Test files follow the pytest naming conventions (`test_*.py` or `*_test.py`).
- BDD feature files are in `features/`, and their steps in `features/steps/`.
- Fixtures are defined with `@pytest.fixture`; shared fixtures are in `conftest.py`.
- Use `@pytest.mark.parametrize` for cases that differ only in their data.
- All pytest configuration is in the `[tool.pytest]` table of `pyproject.toml`.
- A test's docstring describes what the test checks.

## Assertion style with PyHamcrest

Every assertion states which comparison it makes, so a reader knows what is tested and a failure shows the value under test.
Choose the matcher that names the check (`instance_of`, `same_instance`, `has_item`) instead of comparing a Boolean expression with `True`
or `False`.

PyHamcrest's `is_` is never used: it only hides which comparison is made.
`is_(x)` returns a matcher `x` unchanged, turns a class into `instance_of(x)` and anything else into `equal_to(x)`.

| Instead of                     | Write                     | Why                                                             |
| ------------------------------ | ------------------------- | --------------------------------------------------------------- |
| `is_(<matcher>)`               | `<matcher>`               | `is_` only forwards; the failure message is identical           |
| `is_(<value>)`, e.g. `is_(42)` | `equal_to(<value>)`       | `is_(value)` silently means `equal_to(value)`                   |
| `is_(<class>)`                 | `instance_of(<class>)`    | `is_(cls)` silently means `instance_of(cls)`                    |
| `is_(None)`                    | `none()`                  | `is_(None)` compares with `==`; `none()` checks identity        |
| `is_not(<value>)`              | `not_(equal_to(<value>))` | a negation only wraps a matcher                                 |
| `is_not(None)`                 | `not_none()`              | `is_not(None)` compares with `!=`; `not_none()` checks identity |
| `is_not(<matcher>)`            | `not_(<matcher>)`         | same behaviour; `is_not` has incomplete type hints              |

Some assertions look valid but test less than they seem:

- `assert_that(x, not <matcher>)` applies Python's `not` to the matcher, which makes the second argument the constant `False`,
  so only the truthiness of `x` is checked.
  Negate with `not_(<matcher>)`.
- A second argument that is not a matcher is the failure message.
  `assert_that(x, expected)` and `assert_that(x, 1)` only check that `x` is truthy; write `assert_that(x, equal_to(expected))`.
- `has_length(greater_than(0))` and `has_length(greater_than_or_equal_to(1))` state "not empty" indirectly.
  When the value is always a sized collection, write `not_(empty())`.
  `not_(empty())` also accepts `None` and any value without a length, such as `5`.
  When such a value must fail, check its type as well, as in `all_of(instance_of(list), not_(empty()))`.
- An assertion that cannot fail tests nothing, such as `has_length(greater_than_or_equal_to(0))`,
  or comparing an expression with itself in `equal_to(x)` or `same_instance(x)`.

CI enforces these rules with `tools/check_hamcrest.py`.

Bare `assert` statements in existing tests may stay.
