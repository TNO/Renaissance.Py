<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Layering check

[Import Linter](https://import-linter.readthedocs.io/) fails the build when a module imports another module that it is not
allowed to depend on. It checks the sources, the unit tests and the tools.

## Where the rules live

The rules are the contracts in `[tool.importlinter]` of `pyproject.toml`. That section is their single source of truth:
[Repository structure](../architecture/repository_structure.md) explains why the rules exist, but does not repeat them.

- `layers`: recipes above parser bindings above the core; within the core, the order of its sub-packages.
- `renaissance-exhaustive`, `core-exhaustive` and `bindings-exhaustive`: every sub-package of `renaissance`, of
  `renaissance.core` and of `renaissance.parser_bindings` has its place, so that a new sub-package cannot escape the rules.
  They are separate from the `layers` contract because only a contract without tests can have a container.
- `bindings-use-model-pattern-matching`: a parser binding does not import `core.rewrite` or `core.processing`.
- `recipes-without-bindings`: a recipe imports a parser binding only if it is parser specific and declares that binding.
- `clang-libclang-independent` and the like: a parser binding imports no other parser binding, one contract per binding.
- `bindings-shared-independent` and `bindings-shared-api`: the shared helpers of the parser bindings import nothing from
  Renaissance.Py, and only the parser bindings import them.
- `core-model-api` and the like: code outside a package imports only its public API, from the package itself, one
  `protected` contract per package of the core, the parser bindings and the recipes. The package and its unit tests may import
  its modules. Import Linter rejects an allowed importer that does not exist, so a package without unit tests, such as
  `recipes.cli`, allows only itself.
- `core-model-format`: only the core and the parser bindings import `core.model.format`.
- `tools-independent`: tools and their tests import nothing from `renaissance` or other tests.
- `tools-used-by-their-tests-only`: nothing but the tools and `test/tools` imports a tool.

Each contract names the packages of the target structure, except for test modules that the migration has not moved yet,
such as `test.search_strategies`.

## Tests follow the same rules

A test module is listed next to the unit it tests and follows the rules of that unit. A unit test of `core.match`, for
example, may import `core.match` and what lies below it, but no parser binding. Test helpers are listed like any other module.

One kind of test code is not checked: the feature tests in `features/`. They are end to end and may import from every layer.
Import Linter cannot analyse that package either, because `features/targets/` holds deliberately malformed Python.

A test helper must be imported through the `test` package (`from test.unit.shared.factories import Factories`), not through the
pytest `pythonpath` (`from unit.shared.factories import Factories`). Import Linter only sees the first form.

## Running it

```powershell
uv run lint-imports
```

CI runs `uv run lint-imports --no-cache`. Run it from the repository root, so that the `test` package resolves to this
repository and not to the `test` package of the standard library.

Import Linter checks indirect imports as well: in the `layers` contract, a chain of imports through a module that no layer
lists counts as an import. A `lazy` import counts too, even when it is only used in annotations and never loads its module at
run time: it is still a design dependency.

## Known violations

A known violation is an `ignore_imports` entry of the contract it breaks, with a comment that gives the reason. An entry that no
longer matches an import fails the check, so the list cannot outlive the problems it describes.

Add an entry only when the fix is a design change that does not belong in the pull request at hand.

The `recipes-without-bindings` contract has a second kind of entry: the declaration of a parser-specific recipe that it depends
on a binding. Its comment gives the reason, based on the code that needs the binding.

## What it does not check

- That every package and module has its `protected` contract. The exhaustive contracts catch a new sub-package of
  `renaissance`, `core` or `parser_bindings`, but not a new recipe; and a `protected` contract lists the modules of its
  package, so a new module is not protected until it is added.
- That the core contains no language- or parser-specific facts. Review enforces that rule.
- A module loaded with `importlib`, by name or from its path, instead of imported. `PythonRefactoring.process` loads a recipe
  by name, so the dependency of `recipes.python_refactoring` on its subclasses is not checked. The tests in `test/tools`
  import the tools, so that the `tools-used-by-their-tests-only` contract sees them.
- Imports from `features/`, which Import Linter cannot analyse (see above).
