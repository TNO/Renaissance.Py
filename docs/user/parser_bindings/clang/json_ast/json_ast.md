<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Clang JSON AST binding

{ #concept-parser-bindings-clang-json-ast }

**Stable ID:** `CONCEPT-PARSER-BINDINGS-CLANG-JSON-AST`

## Purpose

Describe the binding that parses C and C++ code with the clang driver, which dumps its syntax tree as JSON, into nodes, which
the core matches and rewrites.

## Scope

C and C++ source code that an installed clang driver parses. The driver is the one set with
`ClangJsonASTNode.set_compiler_path`, else the one named by the environment variable `RENAISSANCE_CLANG`, else `clang` or
`clang++` on the path.

## Definition

- `ClangJsonTranslationUnit` wraps the JSON dump of a translation unit, and records the references between its nodes.
- `ClangJsonASTNode` is a node: its parser kind is the kind in the JSON dump, and its semantic kind follows from that kind.

Patterns are created with `CPatternFactory` and `CPPPatternFactory` of the libclang binding, which serve the JSON AST nodes
too, until each binding has its own.

## Invariants / guarantees

- A kind without a semantic kind gets `SemanticKind.NODE`.
- When the major version of the driver differs from the version of the bundled libclang, a warning says that the syntax trees
  may differ.

## Extension points

None.

## Non-goals

Resolving references across translation units.

## Related features

None.

## Related tests

`test/unit/parser_bindings/clang/json_ast/`

## Related code

`src/renaissance/parser_bindings/clang/json_ast/`

## API

::: renaissance.parser_bindings.clang.json_ast
    options:
      heading_level: 3
