<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.examples.cpp_clang_lst_example

{ #codemod-recipes-examples-cpp-clang-lst-example }

**Stable ID:** `CODEMOD-RECIPES-EXAMPLES-CPP-CLANG-LST-EXAMPLE`

## Responsibility

Show how the libclang binding represents C++ code: parse `test/features/targets/cpp_example.cpp` with `ClangAdapter` and print
the resulting tree with `ASTShower.show_node`.

## Location

`src/renaissance/recipes/examples/cpp_clang_lst_example.py`

## Public entry points

None: the module is a script whose statements run when it is imported. It reads the C++ file relative to the working
directory.

## Internal structure

Three statements: create a `ClangAdapter` with the native library of the `clang` package, parse the file, and show the
root of the tree. It shows how one parser represents code, so it is to become a unit test of the libclang binding; its import
of that binding is a known violation until then.

## Validated by test modules

None.

## Related concepts

- [Examples](../../../user/recipes/examples/examples.md)
- [libclang](../../../user/parser_bindings/clang/libclang/libclang.md)
