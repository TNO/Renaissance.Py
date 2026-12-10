<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Import resolution module

{ #codemod-import-resolution }

**Stable ID:** `CODEMOD-IMPORT-RESOLUTION`

## Responsibility

Reads the import statements of a Python module and the names they bind, resolves a `from` import to the project file it
imports from, and records which project files import which names from each other.

## Location

`src/renaissance/utils/import_resolution.py`

## Public entry points

- `from_import_sources(module)` maps each name bound at module level to the `(module, level)` of the `from` import that
  binds it last, or to `None` when a class, function, assignment or plain `import` binds it last.
- `from_import_binding(module, name)` returns the `from` import and the alias that bind `name`.
- `imports_name_conditionally(module, name)` tells whether an import inside a module-level `if` or `try` binds `name`.
- `is_import_line(statement)` tells whether a line holds only import statements.
- `resolve_project_module(importing_file, project_root, module, level)` returns the `.py` file a `from` import names.
- `rebase_relative_module(...)` rewrites a relative import of one file so that a file importing from it names the same
  module: through `.sub.file_1`, the `._compat` of `file_1` becomes `.sub._compat`.
- `imported_project_names(file, project_root)` maps each project file to the names `file` imports or reads from it.
- `ProjectImportGraph(files, project_root)` holds `imported_project_names` of every file. `refresh(file)` reads one file
  again, `imported_names(file)` gives the names the other files import from it, and `processing_order()` groups the
  files so that each group comes before the files that import from it.
- `import_from_module`, `import_from_text` and `imported_name` read one import node; `AnyImport` and `AnyImportFrom`
  cover the eager and the lazy (PEP 810) form.

## Internal structure

- The module reads libcst trees, for recipes on the CST backend, where patterns are not supported (#424).
- An absolute import is resolved from `project_root`, a relative one from the importing file's folder, one folder up for
  each extra dot. `<path>.py` is tried before `<path>/__init__.py`. An import that would leave `project_root`, or names
  no file, resolves to `None`, as for the standard library and third-party packages.
- `imported_project_names` records the name an import declares, not its alias, since `from m import T as U` still needs
  `T` in `m`. An attribute read through an imported project module (`import pkg.mod` then `pkg.mod.T`) records `T`.
  Imports inside functions and blocks count too.
- `processing_order` condenses the import graph with networkx: the files of an import cycle form one group, in the
  order of `files`.

## Related features

- [Type parameter modernization](../../user/features/type-parameter-modernization.md)

## Validated by test modules

- `test/utils/test_import_resolution.py`

## Extension points

- A namespace package ([PEP 420](https://peps.python.org/pep-0420/)) as an import's origin: extend
  `resolve_project_module`.

## Non-goals

- A `from origin import *` records `"*"` instead of the names it binds.
- A file that cannot be read, decoded as UTF-8 or parsed by libcst imports nothing.
