<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.libclang.clang_adapter

{ #codemod-parser-bindings-clang-libclang-clang-adapter }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-LIBCLANG-CLANG-ADAPTER`

## Responsibility

Parses C and C++ code with libclang into the LST nodes of the tree-sitter binding.

## Location

`src/renaissance/parser_bindings/clang/libclang/clang_adapter.py`

## Public entry points

`renaissance.parser_bindings.clang.libclang` exports `ClangAdapter`, with `parse(file_path)`, `load_from_text(text, file_name)`
and `to_lst(source_code)`.

## Internal structure

Each libclang cursor becomes an `LSTNode` with the cursor kind as its type, and its spelling, type and location as properties.
A cursor whose spelling is a placeholder becomes a placeholder node. The import of the tree-sitter binding is a known violation,
resolved when clang gets its own node type.

## Validated by test modules

- `test/unit/parser_bindings/clang/libclang/test_clang_adapter___parsing.py`
- `test/unit/parser_bindings/clang/libclang/test_clang_adapter___matcher.py`

## Related concepts

- [Clang libclang binding](../../../../user/parser_bindings/clang/libclang/libclang.md)
- [tree-sitter binding](../../../../user/parser_bindings/tree_sitter/tree_sitter.md)
