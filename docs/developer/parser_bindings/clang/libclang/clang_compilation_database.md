<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.libclang.clang_compilation_database

{ #codemod-parser-bindings-clang-libclang-clang-compilation-database }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-LIBCLANG-CLANG-COMPILATION-DATABASE`

## Responsibility

Walks the translation units of a clang compilation database.

## Location

`src/renaissance/parser_bindings/clang/libclang/clang_compilation_database.py`

## Public entry points

`renaissance.parser_bindings.clang.libclang` exports `CompilationDatabase`, with `walk(typ, path)`, which yields an
`ASTFactory` and the parsed translation unit for each compile command.

## Internal structure

The compiler arguments of each command, without the source file and the `-o` and `-c` options, become the arguments of the
`ASTFactory`, and the directory of the command its working directory. `typ` selects the node type, so the walk serves both clang
bindings. It is lazy: one translation unit is parsed per step.

## Validated by test modules

None of its own; the example `src/renaissance/recipes/examples/walk_compilation_database.py` uses it.

## Related concepts

- [Clang libclang binding](../../../../user/parser_bindings/clang/libclang/libclang.md)
