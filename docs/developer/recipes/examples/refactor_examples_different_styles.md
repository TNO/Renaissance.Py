<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.examples.refactor_examples_different_styles

{ #codemod-recipes-examples-refactor-examples-different-styles }

**Stable ID:** `CODEMOD-RECIPES-EXAMPLES-REFACTOR-EXAMPLES-DIFFERENT-STYLES`

## Responsibility

Show four ways to rewrite the uses of the C type `old` in the same example code.

## Location

`src/renaissance/recipes/examples/refactor_examples_different_styles.py`

## Public entry points

- `example_add_comment_and_commit(factory, pattern_factory)` inserts a comment before each declaration of type `old`, found
  with two patterns, and parses the result again.
- `example_replace_old_by_fancy_new(factory, pattern_factory)` replaces the matches of two patterns with a type placeholder,
  keeping the matches whose placeholder names `old`.
- `example_use_ast_kind_finder(factory, _)` replaces the type references named `old` that `find_nodes` finds with the
  predicate `is_clang_type_reference`.
- `example_use_ast_function_finder(factory, _)` does the same with `ASTFinder.find_all`.
- `main(args)` creates a factory for `ClangASTNode` and a `CPatternFactory`, and runs the four examples.

Each example returns the rewritten code and the code it is expected to be.

## Internal structure

The module-level strings hold the example code and the two expected results. With `ClangASTNode`, the first two examples
do not give the expected result; their tests are expected failures. The imports of the libclang binding are known
violations.

## Validated by test modules

- `test/unit/recipes/examples/test_refactor_examples_different_styles.py`

## Related concepts

- [Examples](../../../user/recipes/examples/examples.md)
- [Rewrite](../../../user/core/rewrite/rewrite.md)
