<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.libclang.cpp_utils

{ #codemod-parser-bindings-clang-libclang-cpp-utils }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-LIBCLANG-CPP-UTILS`

## Responsibility

The reserved keywords of C++, and whether two nodes are of the same kind.

## Location

`src/renaissance/parser_bindings/clang/libclang/cpp_utils.py`

## Public entry points

None; `CPPUtils` and `matches_node_kind` are internal to the binding.

## Internal structure

`CPPUtils.RESERVED_KEYWORDS` is a set of keywords. `matches_node_kind` compares the semantic kinds of two nodes when both have
one, and their parser kinds otherwise. The JSON AST binding uses both; this import is a known violation, resolved when each
binding has its own.

## Validated by test modules

None of its own; it is tested through the nodes and the patterns.

## Related concepts

- [Clang libclang binding](../../../../user/parser_bindings/clang/libclang/libclang.md)
