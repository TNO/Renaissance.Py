<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Python refactoring

{ #concept-recipes-python-refactoring }

**Stable ID:** `CONCEPT-RECIPES-PYTHON-REFACTORING`

## Purpose

Describe the base class of the recipes that rewrite one Python file at a time.

## Scope

One Python file, parsed with the Python standard library `ast` parser or with libcst.

## Definition

- `PythonRefactoring(file, node_class)` parses `file` into nodes of `node_class`: `PythonRstNode` by default, or
  `PythonCstNode`. It is a processor, so a recipe collects its changes with it and commits them.
- A recipe is a subclass that overrides `run`.
- `PythonRefactoring.process(class_name, file)` runs the recipe `class_name` from the module of its name in snake case
  under `renaissance.recipes`, unless `file` is excluded by the recipe's black list or white list pattern.
- `replace_stmt(find, repl)` replaces each match of the statements `find` with `repl`, in which each placeholder is
  replaced by the code it matched.
- `body`, `extract_call_arguments`, `class_base_arguments` and `class_declares_base` give a recipe the top-level statements
  of the file, the arguments of a call and the declared base classes of a class.

## Invariants / guarantees

- `replace_stmt` raises `NotImplementedError` for a recipe that parses with `PythonCstNode`, which does not support
  patterns.
- `class_declares_base` checks only the bases in the class header; it does not follow inheritance.

## Extension points

A subclass of `PythonRefactoring`, with its `run`.

## Non-goals

Recipes for other languages than Python.

## Related features

- [Type parameter modernization](../../features/type_parameter_modernization.md)

## Related tests

`test/unit/recipes/python_refactoring/`

## Related code

`src/renaissance/recipes/python_refactoring/`

## API

::: renaissance.recipes.python_refactoring
    options:
      heading_level: 3
