<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.examples.remove_unused_variable

{ #codemod-recipes-examples-remove-unused-variable }

**Stable ID:** `CODEMOD-RECIPES-EXAMPLES-REMOVE-UNUSED-VARIABLE`

## Responsibility

Show two ways to remove the unused local variables from C code: with a recipe, and with the core directly.

## Location

`src/renaissance/recipes/examples/remove_unused_variable.py`

## Public entry points

- `remove_unused_variable_using_refactor_method(node_type)` runs `CleanupRefactoring.remove_unused_variables` on an
  `ASTProcessor` for the example code.
- `remove_unused_variable_low_level(node_type)` finds the declarations in compound statements with `find_nodes` and removes
  those that nothing references with `ASTRewriter.remove`.

Each returns the rewritten code and the code it is expected to be.

## Internal structure

`remove_unused_variable_low_level` parses with `ClangJsonASTNode` whatever `node_type` it gets; `node_type` only names the
printed results. The imports of the clang bindings are known violations.

## Validated by test modules

- `test/unit/recipes/examples/test_remove_unused_variable.py`

## Related concepts

- [Examples](../../../user/recipes/examples/examples.md)
- [Cleanup refactoring](../../../user/recipes/cleanup_refactoring/cleanup_refactoring.md)
