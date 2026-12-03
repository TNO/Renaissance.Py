<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.examples.walk_compilation_database

{ #codemod-recipes-examples-walk-compilation-database }

**Stable ID:** `CODEMOD-RECIPES-EXAMPLES-WALK-COMPILATION-DATABASE`

## Responsibility

Show how to walk the translation units of a clang compilation database.

## Location

`src/renaissance/recipes/examples/walk_compilation_database.py`

## Public entry points

`main(args)` walks the compilation database at `args[0]` with `CompilationDatabase.walk`, once for `ClangASTNode` and once
for `ClangJsonASTNode`; it shows each translation unit and prints the text of its functions. Run as a script, it walks
`features/targets/compile_commands.json`.

## Internal structure

The script imports the `targets` package of `features/` to find the compilation database. The imports of the clang bindings
are known violations.

## Validated by test modules

None.

## Related concepts

- [Examples](../../../user/recipes/examples/examples.md)
- [libclang](../../../user/parser_bindings/clang/libclang/libclang.md)
