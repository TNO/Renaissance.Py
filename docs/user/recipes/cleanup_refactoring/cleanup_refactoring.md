<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Cleanup refactoring

{ #concept-recipes-cleanup-refactoring }

**Stable ID:** `CONCEPT-RECIPES-CLEANUP-REFACTORING`

## Purpose

Describe the recipe steps that clean up code.

## Scope

The tree of one processor, of any parser that marks statements and declarations with semantic kinds.

## Definition

- `CleanupRefactoring.remove_unused_variables` removes the parent of each declaration in a statement that nothing references,
  such as the statement `int x = 1;` when `x` is not used.

## Invariants / guarantees

- The steps collect changes in the processor; they do not commit them.
- `CleanupRefactoring` only groups its steps; it cannot be instantiated.

## Extension points

None.

## Non-goals

Committing the changes, which is the task of the processor.

## Related features

- [Transformation workflows](../../features/transformation_workflows.md)

## Related tests

`test/unit/recipes/cleanup_refactoring/`

## Related code

`src/renaissance/recipes/cleanup_refactoring/`

## API

::: renaissance.recipes.cleanup_refactoring
    options:
      heading_level: 3
