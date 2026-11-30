<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.libclang.kinds

{ #codemod-parser-bindings-clang-libclang-kinds }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-LIBCLANG-KINDS`

## Responsibility

Maps the kinds of clang nodes onto the semantic kinds of the core.

## Location

`src/renaissance/parser_bindings/clang/libclang/kinds.py`

## Public entry points

None; `CLANG_KIND_MAP` is internal to the binding.

## Internal structure

One dictionary, with the spelling of each kind in libclang, such as `FUNCTION_DECL`, and in the JSON dump, such as
`FunctionDecl`. The JSON AST binding uses it too; this import is a known violation, resolved when each binding has its own map.

## Validated by test modules

None of its own; `test/unit/parser_bindings/clang/json_ast/test_clang_json_ast_node___protocol_metadata.py` checks some of its
entries.

## Related concepts

- [Clang libclang binding](../../../../user/parser_bindings/clang/libclang/libclang.md)
