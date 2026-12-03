<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.cleanup_refactoring.cleanup_refactoring

{ #codemod-recipes-cleanup-refactoring-cleanup-refactoring }

**Stable ID:** `CODEMOD-RECIPES-CLEANUP-REFACTORING-CLEANUP-REFACTORING`

## Responsibility

Recipe steps that clean up code: removing the declarations of unused variables.

## Location

`src/renaissance/recipes/cleanup_refactoring/cleanup_refactoring.py`

## Public entry points

`renaissance.recipes.cleanup_refactoring` exports `CleanupRefactoring`: `remove_unused_variables(processor)` removes, with
`processor`, the parent of each declaration in a statement that nothing references, with its comments and whitespace.

## Internal structure

`CleanupRefactoring` is a namespace of static methods; its constructor raises an exception.

The module uses only the core: it finds statements and declarations by their semantic kind, so it works for each parser that
sets these kinds.

## Validated by test modules

- `test/unit/recipes/cleanup_refactoring/test_cleanup_refactoring.py`

## Related concepts

- [Cleanup refactoring](../../../user/recipes/cleanup_refactoring/cleanup_refactoring.md)
