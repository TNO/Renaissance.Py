<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.type_checking_to_lazy.type_checking_to_lazy

{ #codemod-recipes-type-checking-to-lazy-type-checking-to-lazy }

**Stable ID:** `CODEMOD-RECIPES-TYPE-CHECKING-TO-LAZY-TYPE-CHECKING-TO-LAZY`

## Responsibility

Replace the module-level `if TYPE_CHECKING:` blocks that only hold imports by those imports, made lazy.

## Location

`src/renaissance/recipes/type_checking_to_lazy/type_checking_to_lazy.py`

## Public entry points

`renaissance.recipes.type_checking_to_lazy` exports `TypeCheckingToLazy(file)`, a `PythonRefactoring`. The `rejuvenate`
command runs it as `rejuvenate refactor TypeCheckingToLazy [FILE]`.

## Internal structure

`TYPE_CHECKING_BLOCKS` holds one statement pattern per form of the block. `run()` matches each pattern against the
module-level statements only. For a match whose imports all pass `_can_be_lazy`, it replaces the block by its imports,
with `_make_lazy` as the transform of each import, and then commits.

`_can_be_lazy` reads the stdlib `ast` node of the import, because patterns cannot yet tell a star import or a
`__future__` import apart. This import of the Python ast binding is a declared dependency in `recipes-without-bindings`.

## Validated by test modules

- `test/unit/recipes/type_checking_to_lazy/test_type_checking_to_lazy.py`

## Related concepts

- [TYPE_CHECKING to lazy](../../../user/recipes/type_checking_to_lazy/type_checking_to_lazy.md)
- [Refactoring recipes](../../architecture/modules/recipes.md)
