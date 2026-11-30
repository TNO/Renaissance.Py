<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.libclang.clang_ast_node

{ #codemod-parser-bindings-clang-libclang-clang-ast-node }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-LIBCLANG-CLANG-AST-NODE`

## Responsibility

Wraps the cursors of libclang as nodes of the core.

## Location

`src/renaissance/parser_bindings/clang/libclang/clang_ast_node.py`

## Public entry points

`renaissance.parser_bindings.clang.libclang` exports:

- `ClangASTNode`, with `load(file_path, extra_args, working_dir)` and `load_from_text(text, file_name, extra_args, working_dir)`,
  and the node protocol: parser and semantic kind, children, signature, offsets, siblings, `references` and `referenced_by`;
- `ClangTranslationUnit`, the parsed translation unit, with its macro expansions and the references between its nodes.

## Internal structure

The class configures libclang with the native library of the `clang.native` package, and parses with a detailed preprocessing
record and all comments. The semantic kind is looked up in `CLANG_KIND_MAP`. The references are built on first use, from the
cursor that libclang resolves each reference to.

## Validated by test modules

- `test/unit/parser_bindings/clang/libclang/test_clang_ast_node___factory.py`
- `test/unit/parser_bindings/clang/libclang/test_clang_ast_node___matcher.py`
- `test/unit/parser_bindings/clang/libclang/test_clang_ast_node___parsing.py`
- `test/unit/parser_bindings/clang/libclang/test_clang_ast_node___references.py`
- `test/unit/parser_bindings/clang/libclang/test_clang_ast_node___shower.py`

## Related concepts

- [Clang libclang binding](../../../../user/parser_bindings/clang/libclang/libclang.md)
