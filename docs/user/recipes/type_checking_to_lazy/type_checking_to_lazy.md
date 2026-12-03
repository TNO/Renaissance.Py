<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# TYPE_CHECKING to lazy

{ #concept-recipes-type-checking-to-lazy }

**Stable ID:** `CONCEPT-RECIPES-TYPE-CHECKING-TO-LAZY`

## Purpose

Describe the recipe that turns module-level `if TYPE_CHECKING:` import blocks into PEP 810 lazy imports.

## Scope

One Python file whose project targets Python 3.15 or later.

## Definition

`TypeCheckingToLazy(file)` is a `PythonRefactoring`. `run()` replaces each module-level `if TYPE_CHECKING:`,
`if typing.TYPE_CHECKING:` or `if False:` block that only holds imports by those imports, each with `lazy` in front, and
commits the result.

## Invariants / guarantees

- A block stays unchanged when it has an `else` or `elif`, holds a statement that is not an import, a star import or a
  `__future__` import, or is not at module level.
- An import that is already lazy keeps a single `lazy`.

## Extension points

A new form of the block is a new pattern in `TYPE_CHECKING_BLOCKS`.

## Non-goals

Removing `from typing import TYPE_CHECKING` once nothing uses it, and formatting the result: `ruff` does both.

## Related features

- [TYPE_CHECKING to lazy imports](../../features/type_checking_to_lazy_imports.md)

## Related tests

`test/unit/recipes/type_checking_to_lazy/`

## Related code

`src/renaissance/recipes/type_checking_to_lazy/`

## API

::: renaissance.recipes.type_checking_to_lazy
    options:
      heading_level: 3
