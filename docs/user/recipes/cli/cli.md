<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# CLI

{ #concept-recipes-cli }

**Stable ID:** `CONCEPT-RECIPES-CLI`

## Purpose

Describe the `rejuvenate` command, which runs a refactoring recipe, the Python extractor or the AST viewer from the command
line.

## Scope

The Python files in and below the current directory, or one given Python file.

## Definition

`rejuvenate` takes a subcommand as its first argument:

- `rejuvenate refactor <Refactoring> [file]` runs the refactoring recipe named `<Refactoring>`, for example `UnitToPytest`,
  on `file`, or on every Python file in and below the current directory when `file` is left out. The recipe is the class
  `<Refactoring>` of the package `renaissance.recipes.<refactoring>`, the snake case of its name.
- `rejuvenate extract <graph file>` runs the Python extractor on every Python file in and below the current directory, and
  saves the graph to `<graph file>`.
- `rejuvenate inspect <file> <focus>` prints the AST of the Python file `file`; each `|<focus>` in its text is shown in red.

## Invariants / guarantees

- The Python files in and below the current directory skip hidden files and directories, `__pycache__` and `venv`.
- A refactoring recipe skips the files that its black list or white list excludes.

## Extension points

A refactoring recipe that follows the naming rule of `refactor` can be run without changing the command.

## Non-goals

Options, help text and error messages: without a subcommand the command fails, and an unknown subcommand does nothing.

## Related features

None.

## Related tests

None.

## Related code

`src/renaissance/recipes/cli/`

## API

::: renaissance.recipes.cli
    options:
      heading_level: 3
