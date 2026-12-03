<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.cli.cli

{ #codemod-recipes-cli-cli }

**Stable ID:** `CODEMOD-RECIPES-CLI-CLI`

## Responsibility

Run the subcommands of the `rejuvenate` command.

## Location

`src/renaissance/recipes/cli/cli.py`

## Public entry points

`renaissance.recipes.cli` exports `refactor()`, the entry point of the `rejuvenate` script in `[project.scripts]` of
`pyproject.toml`. It reads its subcommand and arguments from `sys.argv`.

## Internal structure

`refactor()` compares `sys.argv[1]` with each subcommand in turn:

- `refactor` calls `PythonRefactoring.process` for the given file, or for each file that `PythonScanner` finds;
- `extract` runs `PythonExtractor.process` on each file that `PythonScanner` finds, then `save_graph`;
- `inspect` loads the file as a `PythonRstNode` and shows it with `ASTShower`, with `ASTShower.focus` set to `|<focus>`.

The imports of the project scanners and of the Python ast binding are known violations of `recipes-without-bindings`.

## Validated by test modules

None.

## Related concepts

- [CLI](../../../user/recipes/cli/cli.md)
- [Refactoring recipes](../../architecture/modules/recipes.md)
