<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.examples.refactor_with_nested_compositions

{ #codemod-recipes-examples-refactor-with-nested-compositions }

**Stable ID:** `CODEMOD-RECIPES-EXAMPLES-REFACTOR-WITH-NESTED-COMPOSITIONS`

## Responsibility

Show how to rewrite the matches of two patterns in one pass, and how to rewrite nested matches by repeating the pass.

## Location

`src/renaissance/recipes/examples/refactor_with_nested_compositions.py`

## Public entry points

`refactor_with_nested_compositions(args)` returns the rewritten code. `args[1]`, when given, is the file to rewrite and the
other arguments go to the factory; otherwise it rewrites the example code of the module.

## Internal structure

The first pattern matches `if(a==1){$$stmts;}` and is replaced by `if(isAOne){...}` with the same statements; the second
matches a call `f1($a,$b,$c)` and is replaced by `f2($a,$c)`. `find_all` finds the matches of both in one pass; the loop
parses the rewritten code again until the rewriter has no changes. The imports of the libclang binding are known violations.

## Validated by test modules

- `test/unit/recipes/examples/test_refactor_with_nested_compositions.py`

## Related concepts

- [Examples](../../../user/recipes/examples/examples.md)
- [Rewrite](../../../user/core/rewrite/rewrite.md)
