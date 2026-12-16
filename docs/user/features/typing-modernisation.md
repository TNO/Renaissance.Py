<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Typing modernisation { #feature-typing-modernisation }

**Stable ID:** `FEATURE-TYPING-MODERNISATION`

## User-facing summary

The migration CLI modernises the type hints of a whole project with the typing recipes. Each recipe is a rule that
`--select` and `--ignore` choose (see *Rules*):

1. [PEP 695 type parameters](pep-695-type-parameters.md) (`localize`, `pep695`, `orphans`): legacy `TypeVar`,
   `ParamSpec` and `TypeVarTuple` declarations become PEP 695 syntax, also when they are imported from another
   project file.
1. [Self type](self-type.md) (`self-type`): `def copy(self: T) -> T` becomes `def copy(self) -> Self`.
1. [Private type parameters](private-type-parameters.md) (`private-names`): `def f[_T](x: _T)` becomes
   `def f[T](x: T)`.
1. [TYPE_CHECKING to lazy imports](type-checking-to-lazy-imports.md) (`lazy-imports`): with `--py 3.15` or higher,
   the imports of `if TYPE_CHECKING:` blocks become lazy.

Unlike a recipe run on one file, the CLI resolves imports between the project's files, runs `ruff` on the files it
changed, and writes a report with a commit message. On xarray, it converted type parameters in 8 files
([pydata/xarray#11768](https://github.com/pydata/xarray/pull/11768/commits/bb6033218eee48be64aba921265e3dd4e5aea106)).

Files are processed origins first, and again while the names other files import from them change. A declaration left
unused by localisation is therefore removed in the same run.

## Inputs

A `.py` file or a directory, and `--py`, the oldest Python version the project supports (see *API entry points*).
Imports are resolved against `<path>` (in a `src/` layout, pass `src/`).

### Shared declaration files { #feature-typing-modernisation-exclude }

The tool cannot see other projects, so a declaration that nothing in the project uses is removed, unless `__all__`
lists it. To keep a shared file such as `types.py`, name it with `--exclude`, relative to `<path>`. A directory
stands for every Python file under it. The files are not processed, and files importing from them keep that import, so
their functions using it are not converted.

```shell
python src/rejuvenation/migration_type_recipes.py ./some_repo --py 3.12 --exclude pkg/types.py,pkg/aliases.py,tests
```

### Disabling localisation { #feature-typing-modernisation-ignore-localize }

A localised `T` is a copy, a different object from the original, so code that compares type parameters with `is`
sees two objects. `--ignore localize` keeps every project import of a type parameter, so the functions using it are not
converted. Unlike `--exclude`, every file is still processed.

```shell
python src/rejuvenation/migration_type_recipes.py ./some_repo --py 3.12 --ignore localize
```

### Python version gates { #feature-typing-modernisation-version-gates }

`--py` is the oldest Python version the project supports, not the one running the tool. It must be 3.12 or higher,
since [PEP 695](https://peps.python.org/pep-0695/) syntax is a `SyntaxError` before that. Syntax from a later PEP is
only written when `--py` allows it: `default=` from 3.13 (see
[PEP 696 version gate](pep-695-type-parameters.md#feature-pep-695-type-parameters-pep696-version-gate)), and
[lazy imports](type-checking-to-lazy-imports.md) from 3.15.

## Outputs / effects

- Files are changed in place, then cleaned up by the ruff rules (see *The ruff rules*).
- With `--report`, each refused change is listed with its reason (see *Constraints*). Without it, only the number of
  files left for manual review and their reasons are printed.
- A file under `ERRORS` may be partly changed, since each phase is saved before the next one runs. A file that is not
  valid UTF-8 is listed there with its `UnicodeDecodeError`, and left unchanged.

### Known limitations

The report does not explain these cases, so check the result with `git diff`. The limitations of each recipe are on its
own page.

| Case                                                | Result                                                                                       |
| --------------------------------------------------- | -------------------------------------------------------------------------------------------- |
| `requires-python` in `pyproject.toml`               | Not read: `--py` decides which syntax is written                                             |
| `_T` refused in one function of a file              | Renamed in the file's other functions; the report lists `_T` both as modified and for review |
| `--ignore ruff-imports,ruff-format`                 | Added imports are not merged or sorted; unused imports and extra blank lines stay            |
| CRLF line endings                                   | A changed file is written back with LF                                                       |

## Constraints

Each case below stops one change. With `--report`, it is listed under `NEEDS MANUAL REVIEW` with this message:

| Report message                                                                           | Section                                                                                                                                       |
| ---------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| Declares a `default=` (PEP 696), …                                                       | [PEP 696 version gate](pep-695-type-parameters.md#feature-pep-695-type-parameters-pep696-version-gate)                                        |
| Every function using it also uses a type variable that can't be converted                | [Shares a function with a refused one](pep-695-type-parameters.md#feature-pep-695-type-parameters-shares-function-with-unconvertible)         |
| Exported via `__all__`                                                                   | [Exported via `__all__`](pep-695-type-parameters.md#feature-pep-695-type-parameters-declared-type-parameter-exported)                         |
| Only used inside a class that is generic over it                                         | [Only used inside a generic class](pep-695-type-parameters.md#feature-pep-695-type-parameters-used-in-generic-class)                          |
| Declaration uses a name that isn't available at module level …                           | [Name not available at module level](pep-695-type-parameters.md#feature-pep-695-type-parameters-name-not-at-module-level)                     |
| Origin module imports `TypeVar`/`ParamSpec`/`TypeVarTuple` inside an `if`/`try` block, … | [Origin imports `TypeVar` conditionally](pep-695-type-parameters.md#feature-pep-695-type-parameters-origin-imports-constructor-conditionally) |
| Imported directly by another file in the target project                                  | [Imported by another project file](pep-695-type-parameters.md#feature-pep-695-type-parameters-imported-elsewhere-in-project)                  |
| Name without its leading underscore is already used …                                    | [New name not free](private-type-parameters.md#feature-private-type-parameters-new-name-not-free)                                             |
| A use of it is written in a form the tool can't rewrite, …                               | [Use cannot be rewritten](private-type-parameters.md#feature-private-type-parameters-use-not-renameable)                                      |
| Read by a decorator or parameter default of the function or class                        | [Read by a decorator or default](private-type-parameters.md#feature-private-type-parameters-read-by-decorator-or-default)                     |

## Related concepts

- [Rewrite semantics](../concepts/rewrite-semantics.md)
- [Type parameters](../concepts/type-parameters.md)

## Verified by test modules

- `test/rejuvenation/test_migration_type_recipes.py`
- `test/utils/test_import_resolution.py`
- `test/utils/test_ruff_utils.py`

## Implemented by code modules

- [Refactoring recipes](../../developer/modules/recipes.md)
- `src/rejuvenation/migration_type_recipes.py` (the CLI)
- `src/renaissance/recipes/outcome.py` and `type_parameter_rules.py` (the report's reasons)
- `src/renaissance/utils/import_resolution.py` and `ruff_utils.py`

## API entry points

```shell
python src/rejuvenation/migration_type_recipes.py <path> --py MAJOR.MINOR \
    [--report PATH] [--select RULE,...] [--ignore RULE,...] [--exclude PATH,...]
```

| Argument             | Effect                                                                                             |
| -------------------- | -------------------------------------------------------------------------------------------------- |
| `<path>`             | A `.py` file, or a directory scanned recursively                                                   |
| `--py MAJOR.MINOR`   | Required. The oldest Python version the project supports, 3.12 or higher                           |
| `--report PATH`      | Write the Markdown report to `PATH`. Without it, no report is written                              |
| `--select RULE,...`  | Run only these rules (see *Rules*). `ALL`, the default, runs every rule                            |
| `--ignore RULE,...`  | Do not run these rules                                                                             |
| `--exclude PATH,...` | Leave these files and directories untouched, relative to `<path>` (see *Shared declaration files*) |

A directory scan skips names starting with `.`, and `__pycache__` and `venv` directories. Files are changed in place,
so run the tool on a clean git checkout.

### Rules { #feature-typing-modernisation-rules }

The rules run in this order:

| Rule            | Effect                                                                                  | Recipe                                                            |
| --------------- | --------------------------------------------------------------------------------------- | ----------------------------------------------------------------- |
| `localize`      | Replace imports of project type parameters by a copy of their declaration               | [PEP 695 type parameters](pep-695-type-parameters.md)             |
| `self-type`     | Replace a `TypeVar` that annotates `self` or `cls` by `Self`                            | [Self type](self-type.md)                                         |
| `pep695`        | Convert the functions to PEP 695 syntax                                                 | [PEP 695 type parameters](pep-695-type-parameters.md)             |
| `orphans`       | Remove declarations that nothing uses                                                   | [PEP 695 type parameters](pep-695-type-parameters.md)             |
| `private-names` | Drop the leading underscore of PEP 695 type parameters                                  | [Private type parameters](private-type-parameters.md)             |
| `lazy-imports`  | Make the imports of `TYPE_CHECKING` blocks lazy, with `--py 3.15` or higher             | [TYPE_CHECKING to lazy imports](type-checking-to-lazy-imports.md) |
| `ruff-imports`  | Remove unused imports and sort the imports of the modified files (see *The ruff rules*) |                                                                   |
| `ruff-format`   | Format the modified files (see *The ruff rules*)                                        |                                                                   |

`--select` and `--ignore` take a comma-separated list and can be repeated. A rule named in `--select` that cannot run
is a usage error: `localize` without `pep695`, or `lazy-imports` below `--py 3.15`. With `ALL`, `lazy-imports` is
skipped below 3.15.

```shell
python src/rejuvenation/migration_type_recipes.py ./some_repo --py 3.12 --select pep695,orphans
```

### The ruff rules

The CLI runs two commands on the modified files:

1. `ruff-imports`: `ruff check --fix --select F401,I001` removes unused imports, such as `TYPE_CHECKING`, and sorts
   the imports.
1. `ruff-format`: `ruff format` formats the files.

- Both change whole files, including imports and lines the tool did not touch.
- `ruff`'s `--select` replaces the project's `select` and `ignore`; its other settings, such as `per-file-ignores` and
  `line-length`, still apply. A project without a `ruff` configuration gets the one of the directory the CLI runs from.
- Without `ruff` in the environment that runs the CLI, the ruff rules are silently skipped.

### Output

The CLI prints `File <path> checked.` per file, or `checked again.` when a file is processed again, and then
`File <path> failed: <error>` for each file under `ERRORS`. It then prints the commit message if a file was modified,
and otherwise only its last line, `N files left for manual review: ...`, if a file needs review. With `--report`, a run
where `shapes.py` declares and uses `T`, `main.py` imports it and
`box.py` has `class Box(Generic[T])` writes:

````text
Renaissance migration report
Processed 3 files: 2 modified, 1 need manual review, 0 clean, 0 errors

**TYPE PARAMETERS BY KIND**

| Kind           | Reported | Fixed | Needs review |
| -------------- | -------- | ----- | ------------ |
| `TypeVar`      | 3        | 2     | 1            |
| `ParamSpec`    | 0        | 0     | 0            |
| `TypeVarTuple` | 0        | 0     | 0            |

**UNSAFE REASONS, MOST COMMON FIRST**

| Reason                                           | Count |
| ------------------------------------------------ | ----- |
| only used inside a class that is generic over it | 1     |

**MODIFIED (2)**
  `main.py`
    `T`: import replaced by a local declaration, converted to PEP 695 in functions

  `shapes.py`
    `T`: converted to PEP 695 in functions

**NEEDS MANUAL REVIEW (1)**
  https://tno.github.io/Renaissance.Py/user/features/typing-modernisation/

**Only used inside a class that is generic over it**
  `box.py`: `T`

**ERRORS (0)**

**COMMIT MESSAGE**

```text
Convert type parameters to PEP 695 syntax in 2 files (Python 3.12+).

- converted to PEP 695 in functions: T (2 files)
- import replaced by a local declaration: T

1 file left for manual review: only used inside a class that is generic over it (1).
```
````

- Paths are relative to `<path>`. A file can be both modified and in need of review, so the first line can add up to
  more than the total.
- The kinds table counts each name once per file. A name with a reason for review counts as *Needs review*, even when
  it was also converted. The reasons table counts names, and is left out when nothing needs review.
- `MODIFIED` uses four actions: converted to PEP 695 in functions, import replaced by a local declaration, unused
  declaration removed, and leading underscore removed. A file can also get a line such as `2 methods use Self` or
  `2 imports made lazy`. A method that `self-type` leaves unchanged is not listed.
- `EXCLUDED` lists the `--exclude` paths, a directory with its number of files. Their files are not counted as
  processed. With `--exclude` or `--ignore localize`, the kinds table gets an `Ignored` column: each name kept
  imported, once per importing file.
- `ERRORS` gives each file with the first line of its error. The other lines of an error, such as the code excerpt
  of a syntax error, follow in a code block.
- `COMMIT MESSAGE` is left out when no file was modified. It lists at most ten names per action, and the number
  of methods that use `Self` and of lazy imports. It starts with `Convert type parameters to PEP 695 syntax in N files`
  when a function was converted and both numbers are zero, and with `Modernise N files` otherwise.

### Exit codes

| Code | Meaning                                                                                                                                                                                                  |
| ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0    | The run completed, also when names need manual review                                                                                                                                                    |
| 1    | The run stopped on an uncaught exception                                                                                                                                                                 |
| 2    | Usage error, before any file is changed: a missing path, a file that is not `.py`, an invalid `--py`, an unknown or impossible rule (see *Rules*), or a missing `--exclude` path or `--report` directory |
| 3    | At least one file raised an exception (see `ERRORS`)                                                                                                                                                     |

## Change considerations

See *Extension points* in [Refactoring recipes](../../developer/modules/recipes.md).
