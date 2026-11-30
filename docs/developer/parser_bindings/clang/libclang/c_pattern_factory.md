<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.libclang.c_pattern_factory

{ #codemod-parser-bindings-clang-libclang-c-pattern-factory }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-LIBCLANG-C-PATTERN-FACTORY`

## Responsibility

Creates patterns from C and C++ text: expressions, declarations and statements, with placeholders such as `$x`.

## Location

`src/renaissance/parser_bindings/clang/libclang/c_pattern_factory.py`

## Public entry points

`renaissance.parser_bindings.clang.libclang` exports:

- `CPatternFactory`, with `create`, `create_expression`, `create_declaration(s)` and `create_statement(s)`;
- `CPPPatternFactory`, which adds `create_constructor_call` for C++.

## Internal structure

A pattern is compiled as a complete translation unit: a header taken from a reference node (its includes, macros and
declarations), a declaration of each free name in the text, and a function with a reserved name whose body is the text. The
pattern is then taken from the body of that function. The nodes are created with an `ASTFactory`, so the factory serves the
nodes of both clang bindings; each binding gets its own pattern factory.

## Validated by test modules

- `test/unit/parser_bindings/clang/libclang/test_c_pattern_factory___patterns.py`
- `test/unit/parser_bindings/clang/libclang/test_c_pattern_factory___matcher.py`

## Related concepts

- [Clang libclang binding](../../../../user/parser_bindings/clang/libclang/libclang.md)
