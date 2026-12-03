<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Clang libclang binding

{ #concept-parser-bindings-clang-libclang }

**Stable ID:** `CONCEPT-PARSER-BINDINGS-CLANG-LIBCLANG`

## Purpose

Describe the binding that parses C and C++ code with libclang, the C interface of clang, into nodes, which the core matches
and rewrites.

## Scope

C and C++ source code that the bundled libclang parses, alone or as listed in a compilation database.

## Definition

- `ClangTranslationUnit` wraps a translation unit that libclang parsed, with its macro expansions and the references between
  its nodes.
- `ClangASTNode` is a node: its parser kind is the libclang cursor kind, and its semantic kind follows from that kind.
- `CPatternFactory` and `CPPPatternFactory` create patterns with placeholders such as `$x` from C and C++ text. They create the
  nodes with an `ASTFactory`, so they serve the JSON AST nodes too, until each binding has its own.
- `CompilationDatabase` walks the translation units of a compilation database, with the compiler arguments of each.
- `ClangAdapter` parses C and C++ code with libclang into tree-sitter LST nodes.
- `is_clang_compound_statement` and `is_clang_type_reference` recognize a block and a reference to a type.

## Invariants / guarantees

- A cursor kind without a semantic kind gets `SemanticKind.NODE`.
- `references` and `referenced_by` follow the cursor that libclang resolves a reference to, within the translation unit.

## Extension points

None.

## Non-goals

Resolving references across translation units.

## Related features

- [Rewrite semantics](../../../features/rewrite_semantics.md)

## Related tests

`test/unit/parser_bindings/clang/libclang/`

## Related code

`src/renaissance/parser_bindings/clang/libclang/`

## API

::: renaissance.parser_bindings.clang.libclang
    options:
      heading_level: 3
