<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Examples

{ #concept-recipes-examples }

**Stable ID:** `CONCEPT-RECIPES-EXAMPLES`

## Purpose

Describe the example applications that show how to find and rewrite code with Renaissance.Py.

## Scope

The modules of `renaissance.recipes.examples`. All but `descendant_search` work on C or C++ code, with the clang bindings.

## Definition

- `cpp_clang_lst_example`: parsing `test/features/targets/cpp_example.cpp` with the libclang `ClangAdapter` and printing the
  resulting tree with `ASTShower`.
- `descendant_search`: `find_descendant_match`, the matches of an inner pattern within the matches of an outer pattern.
- `refactor_examples_different_styles`: four ways to rewrite the uses of the type `old`: inserting a comment before the
  matched declarations, replacing the matches of a pattern whose placeholder names `old`, and replacing the type references
  that `find_nodes` or `ASTFinder.find_all` finds with a clang predicate.
- `refactor_with_nested_compositions`: rewriting the matches of two patterns, an `if` statement and a call, in one pass, and
  repeating the pass on the rewritten code until nothing changes, so nested matches are rewritten too.
- `remove_unused_variable`: removing unused local variables, once with `CleanupRefactoring.remove_unused_variables` and once
  with `find_nodes` and `ASTRewriter.remove`.
- `replace_if_with_ternary`: replacing an `if`-`else` whose branches differ only in the value assigned to `b` by one
  assignment with a conditional expression.
- `walk_compilation_database`: walking a clang compilation database with both clang bindings, showing each translation unit
  and printing its functions.

## Invariants / guarantees

None: the examples are no API, and only their own unit tests import them.

## Extension points

None.

## Non-goals

A stable API.

## Related features

- [Find](../../features/find.md)
- [Modify](../../features/modify.md)
- [Pattern matching](../../features/pattern_matching.md)

## Related tests

`test/unit/recipes/examples/`

## Related code

`src/renaissance/recipes/examples/`

## API

`renaissance.recipes.examples` exports nothing, so this section shows its docstring only.

::: renaissance.recipes.examples
    options:
      heading_level: 3
