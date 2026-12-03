<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Ruff utils

{ #concept-recipes-ruff-utils }

**Stable ID:** `CONCEPT-RECIPES-RUFF-UTILS`

## Purpose

Describe the ruff fixes and formatting that clean up the files a recipe changed.

## Scope

The Python files a recipe changed, with the ruff settings that apply to each file.

## Definition

- `run_ruff_import_cleanup(paths)` runs `ruff check --fix --select F401,I001` on `paths`: each file loses its unused
  imports and gets its imports sorted.
- `run_ruff_format(paths)` runs `ruff format` on `paths`: each whole file is formatted.

## Invariants / guarantees

- Both do nothing when `paths` is empty.
- Both change the files in place and ignore the exit code of ruff.

## Extension points

None.

## Non-goals

Formatting only the lines a recipe changed; the other ruff rules.

## Related features

- [Type parameter modernization](../../features/type_parameter_modernization.md)

## Related tests

`test/unit/recipes/ruff_utils/`

## Related code

`src/renaissance/recipes/ruff_utils/`

## API

::: renaissance.recipes.ruff_utils
    options:
      heading_level: 3
