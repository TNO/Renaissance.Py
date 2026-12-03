<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.python_refactoring.python_refactoring

{ #codemod-recipes-python-refactoring-python-refactoring }

**Stable ID:** `CODEMOD-RECIPES-PYTHON-REFACTORING-PYTHON-REFACTORING`

## Responsibility

The base class of the recipes that rewrite one Python file at a time, and the helpers these recipes share.

## Location

`src/renaissance/recipes/python_refactoring/python_refactoring.py`

## Public entry points

`renaissance.recipes.python_refactoring` exports `PythonRefactoring[NodeT](file, node_class)`, an `ASTProcessor` of
`file` parsed into nodes of `node_class`; `process(class_name, file)` finds a recipe by its class name and runs it;
`replace_stmt(find, repl)`, `body`, `extract_call_arguments(node)`, `class_base_arguments(class_node)` and
`class_declares_base(class_node, base_name)` serve the recipes; `run()` is overridden by each recipe.

## Internal structure

`process` imports the module `renaissance.recipes.<snake_case(class_name)>` and takes the class `class_name` from it, so a
recipe is found by the name of its module or package.

`snake_case` converts a class name to the name of its module; `to_str` gives the text of a matched node in a replacement.
Both are internal.

The module is parser specific: it parses with the `python.ast` and `python.libcst` bindings. These imports are known
violations, because parsing a file and creating patterns without naming the parser is missing in the core.

## Validated by test modules

- `test/unit/recipes/python_refactoring/test_python_refactoring___base_class.py`
- `test/unit/recipes/python_refactoring/test_python_refactoring___rewrite.py`

## Related concepts

- [Python refactoring](../../../user/recipes/python_refactoring/python_refactoring.md)
- [Refactoring recipes](../../architecture/modules/recipes.md)
