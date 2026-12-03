<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.ruff_utils.ruff_utils

{ #codemod-recipes-ruff-utils-ruff-utils }

**Stable ID:** `CODEMOD-RECIPES-RUFF-UTILS-RUFF-UTILS`

## Responsibility

Clean up and format the files a recipe changed with ruff.

## Location

`src/renaissance/recipes/ruff_utils/ruff_utils.py`

## Public entry points

`renaissance.recipes.ruff_utils` exports `run_ruff_import_cleanup(paths)`, which removes the unused imports and sorts the
imports of each file, and `run_ruff_format(paths)`, which formats each file.

## Internal structure

Each function runs ruff as `python -m ruff` in a subprocess with the interpreter that runs the recipe, without a shell.
Ruff finds the settings that apply to each path itself.

## Validated by test modules

- `test/unit/recipes/ruff_utils/test_ruff_utils.py`

## Related concepts

- [Ruff utils](../../../user/recipes/ruff_utils/ruff_utils.md)
- [Refactoring recipes](../../architecture/modules/recipes.md)
