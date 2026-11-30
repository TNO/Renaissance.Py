<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# parser_bindings.clang.json_ast.clang_json_ast_node

{ #codemod-parser-bindings-clang-json-ast-clang-json-ast-node }

**Stable ID:** `CODEMOD-PARSER-BINDINGS-CLANG-JSON-AST-CLANG-JSON-AST-NODE`

## Responsibility

Wraps the nodes of the JSON dump of the clang syntax tree as nodes of the core.

## Location

`src/renaissance/parser_bindings/clang/json_ast/clang_json_ast_node.py`

## Public entry points

`renaissance.parser_bindings.clang.json_ast` exports:

- `ClangJsonASTNode`, with `load(file_path, extra_args, working_dir)`, `load_from_text(text, file_name, extra_args,
  working_dir)` and `set_compiler_path(path)`, and the node protocol: parser and semantic kind, children, signature, offsets,
  siblings, `references` and `referenced_by`;
- `ClangJsonTranslationUnit`, the parsed translation unit, with the references between its nodes.

## Internal structure

`load` runs the clang driver with `-ast-dump=json` and reads its output. `resolve_compiler` chooses the driver, and
`verify_compiler` warns when its major version differs from the bundled libclang. A declaration gets an inserted child for its
name and, for a built-in type, one for its type, so that patterns can match them. The semantic kind is looked up in
`CLANG_KIND_MAP` of the libclang binding, which also provides the predicates and `CPPUtils`; these imports are known
violations, resolved when each binding has its own.

## Validated by test modules

- `test/unit/parser_bindings/clang/json_ast/test_clang_json_ast_node___matcher.py`
- `test/unit/parser_bindings/clang/json_ast/test_clang_json_ast_node___parsing.py`
- `test/unit/parser_bindings/clang/json_ast/test_clang_json_ast_node___protocol_metadata.py`

## Related concepts

- [Clang JSON AST binding](../../../../user/parser_bindings/clang/json_ast/json_ast.md)
