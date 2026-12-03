<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.examples.replace_if_with_ternary

{ #codemod-recipes-examples-replace-if-with-ternary }

**Stable ID:** `CODEMOD-RECIPES-EXAMPLES-REPLACE-IF-WITH-TERNARY`

## Responsibility

Show how to replace an `if`-`else` by a conditional expression with a pattern and its replacement.

## Location

`src/renaissance/recipes/examples/replace_if_with_ternary.py`

## Public entry points

`replace_if_with_ternary()` rewrites the example code of the module and returns the result.

## Internal structure

The pattern matches an `if`-`else` whose branches are the same statements around an assignment to `b`; the replacement
keeps those statements around `b=($exp) ? $d1:$d2;`. The replacement is wrong when the statements before the assignment
use `b` or change the condition; the TODOs in the code record this. The imports of the libclang binding are known violations.

## Validated by test modules

- `test/unit/recipes/examples/test_replace_if_with_ternary.py`

## Related concepts

- [Examples](../../../user/recipes/examples/examples.md)
- [Rewrite](../../../user/core/rewrite/rewrite.md)
