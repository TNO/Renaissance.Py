<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.libclang.predicates

{ #codemod-parser-bindings-clang-libclang-predicates }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-LIBCLANG-PREDICATES`

## Responsibility

Recognizes clang nodes of a specific parser kind: a reference to a type or a declaration, a block, a macro definition, a method
and a constructor.

## Location

`src/renaissance/parser_bindings/clang/libclang/predicates.py`

## Public entry points

`renaissance.parser_bindings.clang.libclang` exports `is_clang_compound_statement` and `is_clang_type_reference`. The other
predicates are internal to the binding.

## Internal structure

Each predicate checks the parser kind of a node against the spellings of a kind in libclang and in the JSON dump. The JSON AST
binding uses them too; this import is a known violation, resolved when each binding has its own predicates.

## Validated by test modules

- `test/unit/parser_bindings/clang/libclang/test_predicates.py`

## Related concepts

- [Clang libclang binding](../../../../user/parser_bindings/clang/libclang/libclang.md)
