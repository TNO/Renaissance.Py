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

1. [PEP 695 type parameters](pep-695-type-parameters.md) (`pep695`, `orphans`): legacy `TypeVar`, `ParamSpec` and
   `TypeVarTuple` declarations become PEP 695 syntax.
1. [Self type](self-type.md) (`self-type`): `def copy(self: T) -> T` becomes `def copy(self) -> Self`.
1. [Private type parameters](private-type-parameters.md) (`private-names`): `def f[_T](x: _T)` becomes
   `def f[T](x: T)`.
1. [TYPE_CHECKING to lazy imports](type-checking-to-lazy-imports.md) (`lazy-imports`): with `--py 3.15` or higher,
   the imports of `if TYPE_CHECKING:` blocks become lazy.

Unlike a recipe run on one file, the CLI resolves imports between the project's files: a file that imports a type
parameter from another file is converted too, and a declaration that another file still imports stays. It also runs
`ruff` on the files it changed, and writes a report with a commit message. On
xarray, it converted type parameters in 8 files
([pydata/xarray#11768](https://github.com/pydata/xarray/pull/11768/commits/bb6033218eee48be64aba921265e3dd4e5aea106)).

## Inputs

A `.py` file or a directory, and `--py`, the oldest Python version the project supports (see *API entry points*).
Imports are resolved against `<path>` (in a `src/` layout, pass `src/`).

### Shared declaration files { #feature-typing-modernisation-exclude }

The tool cannot see other projects, so a declaration that nothing in the project uses is removed, unless `__all__`
lists it. To keep a shared file such as `types.py`, name it with `--exclude`, relative to `<path>`. A directory
stands for every Python file under it. The files, and any symbolic or hard link to them, are not processed, and a type
parameter imported from one of them is not converted in the importing files.

```shell
python src/rejuvenation/migration_type_recipes.py ./some_repo --py 3.12 --exclude pkg/types.py,pkg/aliases.py,tests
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
- A file under `ERRORS` may be partly changed, since each rule saves its changes before the next one runs. The report
  and the commit message include what the rules before the error did.
- A file that is not valid UTF-8 is listed under `ERRORS` with its `UnicodeDecodeError`, and left unchanged. When it
  declares its encoding, as with `# coding: latin-1`, its imports still count, so the declarations it imports stay.

### Known limitations

The report does not explain these cases, so check the result with `git diff`. The limitations of each recipe are on its
own page.

| Case                                   | Result                                                                                       |
| -------------------------------------- | -------------------------------------------------------------------------------------------- |
| `requires-python` in `pyproject.toml`  | Not read: `--py` decides which syntax is written                                             |
| `_T` refused in one function of a file | Renamed in the file's other functions; the report lists `_T` both as modified and for review |
| `--ignore ruff-imports,ruff-format`    | Added imports are not merged or sorted; unused imports and extra blank lines stay            |
| `--ignore ruff-imports`                | A converted file keeps `from shapes import T`, so `shapes.py` keeps its declaration          |
| CRLF line endings                      | A changed file is written back with LF                                                       |
| `<path>` is one file or a subdirectory | The rest is not read: a declaration that only files outside `<path>` import is removed       |

## Constraints

Each case below stops one change. With `--report`, it is listed under `NEEDS MANUAL REVIEW` with this message:

| Report message                                                                         | Section                                                                                                                               |
| -------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------- |
| Declares a `default=` (PEP 696), …                                                     | [PEP 696 version gate](pep-695-type-parameters.md#feature-pep-695-type-parameters-pep696-version-gate)                                |
| Every function using it also uses a type variable that can't be converted              | [Shares a function with a refused one](pep-695-type-parameters.md#feature-pep-695-type-parameters-shares-function-with-unconvertible) |
| Exported via `__all__`                                                                 | [Exported via `__all__`](pep-695-type-parameters.md#feature-pep-695-type-parameters-declared-type-parameter-exported)                 |
| Only used inside a class that is generic over it                                       | [Only used inside a generic class](pep-695-type-parameters.md#feature-pep-695-type-parameters-used-in-generic-class)                  |
| Imported directly by another file in the target project                                | [Imported by another project file](pep-695-type-parameters.md#feature-pep-695-type-parameters-imported-elsewhere-in-project)          |
| Imported, and its bound, constraints or default use a name this file does not import … | [Type name not in the importing file](pep-695-type-parameters.md#feature-pep-695-type-parameters-type-name-not-in-importer)           |
| Name without its leading underscore is already used …                                  | [New name not free](private-type-parameters.md#feature-private-type-parameters-new-name-not-free)                                     |
| A use of it is written in a form the tool can't rewrite, …                             | [Use cannot be rewritten](private-type-parameters.md#feature-private-type-parameters-use-not-renameable)                              |
| Read by a decorator or parameter default of the function or class                      | [Read by a decorator or default](private-type-parameters.md#feature-private-type-parameters-read-by-decorator-or-default)             |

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
| `self-type`     | Replace a `TypeVar` that annotates `self` or `cls` by `Self`                            | [Self type](self-type.md)                                         |
| `pep695`        | Convert the functions to PEP 695 syntax                                                 | [PEP 695 type parameters](pep-695-type-parameters.md)             |
| `orphans`       | Remove declarations that nothing uses                                                   | [PEP 695 type parameters](pep-695-type-parameters.md)             |
| `private-names` | Drop the leading underscore of PEP 695 type parameters                                  | [Private type parameters](private-type-parameters.md)             |
| `lazy-imports`  | Make the imports of `TYPE_CHECKING` blocks lazy, with `--py 3.15` or higher             | [TYPE_CHECKING to lazy imports](type-checking-to-lazy-imports.md) |
| `ruff-imports`  | Remove unused imports and sort the imports of the modified files (see *The ruff rules*) |                                                                   |
| `ruff-format`   | Format the modified files (see *The ruff rules*)                                        |                                                                   |

`--select` and `--ignore` take a comma-separated list and can be repeated. A rule named in `--select` that cannot run
is a usage error: `lazy-imports` below `--py 3.15`. With `ALL`, `lazy-imports` is
skipped below 3.15.

```shell
python src/rejuvenation/migration_type_recipes.py ./some_repo --py 3.12 --select pep695,orphans
```

### The ruff rules

The CLI runs two commands on the modified files:

1. `ruff-imports`: `ruff check --fix --select F401,I001` removes unused imports, such as `TYPE_CHECKING`, and sorts
   the imports. A declaration that no file imports any more after this is removed by `orphans`, and that file is
   cleaned up the same way. A file from which another project file imports a name that it imports itself, such as
   `from bridge import Shape` where `bridge.py` has `from origin import Shape`, keeps all its imports and only gets
   them sorted.
1. `ruff-format`: `ruff format` formats the files.

- Both change whole files, including imports and lines the tool did not touch.
- `ruff`'s `--select` replaces the project's `select` and `ignore`; its other settings, such as `per-file-ignores` and
  `line-length`, still apply. A project without a `ruff` configuration gets the one of the directory the CLI runs from.
- Without `ruff` in the environment that runs the CLI, the ruff rules are silently skipped.

### Output

The CLI prints `File <path> checked.` per file, and then
`File <path> failed: <error>` for each file under `ERRORS`. It then prints the commit message if a file was modified,
and `N files left for manual review: ...` if a file needs review. With `--report`, a run
where `shapes.py` declares and uses `T`, and `main.py` and `box.py` import it, `box.py` for `class Box(Generic[T])`,
writes to `<path>/review.md`:

````text
Renaissance migration report
Processed 3 files: 2 modified, 2 need manual review, 0 clean, 0 errors

**COMMIT MESSAGE**

```text
Convert type parameters to PEP 695 syntax in 2 files (Python 3.12+).

- converted to PEP 695 in functions: T (2 files)

PEP 695 (Python 3.12) declares type parameters in the function signature, so functions need no TypeVar, ParamSpec or TypeVarTuple declaration.

https://github.com/TNO/Renaissance.Py was used to make all changes.
```

**TYPE PARAMETERS BY KIND**

| Kind           | Reported | Fixed | Needs review |
| -------------- | -------- | ----- | ------------ |
| `TypeVar`      | 3        | 1     | 2            |
| `ParamSpec`    | 0        | 0     | 0            |
| `TypeVarTuple` | 0        | 0     | 0            |

**UNSAFE REASONS, MOST COMMON FIRST**

| Reason                                                  | Count |
| ------------------------------------------------------- | ----- |
| only used inside a class that is generic over it        | 1     |
| imported directly by another file in the target project | 1     |

**MODIFIED (2)**
  `main.py`
    `T`: converted to PEP 695 in functions

  `shapes.py`
    `T`: converted to PEP 695 in functions

**NEEDS MANUAL REVIEW (2)**
  https://tno.github.io/Renaissance.Py/user/features/typing-modernisation/

**Only used inside a class that is generic over it**
  [`box.py`](box.py): [`T`](box.py#L3)

**Imported directly by another file in the target project**
  [`shapes.py`](shapes.py): [`T`](shapes.py#L3)

**ERRORS (0)**
````

- Paths are relative to `<path>`. A file can be modified, in need of review and under `ERRORS` at the same time, so the
  first line can add up to more than the total. A clean file is none of these.
- `NEEDS MANUAL REVIEW` links each file by its path from the report, and each name to its line in the file as the run
  leaves it: its declaration or import, or each PEP 695 type parameter that keeps its underscore. The links open in
  the Markdown preview of VS Code and on GitHub.
- The kinds table counts each name once per file. A name with a reason for review counts as *Needs review*, even when
  it was also converted. The reasons table counts names, each under all its reasons, and is left out when nothing needs
  review.
- `MODIFIED` uses three actions: converted to PEP 695 in functions, unused declaration removed, and leading
  underscore removed. A file can also get a line such as `2 methods use Self` or
  `2 imports moved out of TYPE_CHECKING blocks`. A method that `self-type` leaves unchanged is not listed.
- `EXCLUDED` lists the `--exclude` paths, a directory with its number of files. Their files are not counted as
  processed.
- `ERRORS` gives each file with the first line of its error. The other lines of an error, such as the code excerpt
  libcst gives for a syntax error, follow in a code block.
- `COMMIT MESSAGE` is left out when no file was modified. It lists at most ten names per action, and the number
  of methods that use `Self` and of imports moved out of `TYPE_CHECKING` blocks. It starts with
  `Convert type parameters to PEP 695 syntax in N files` when a function was converted and both numbers are zero, and
  with `Modernise N files` otherwise.
- Each action that changed something gets one sentence explaining it, and so does `ruff format` when it changed a
  file. The message ends with a line naming Renaissance.Py.

### Exit codes

| Code | Meaning                                                                                                                                                                                                                                                                                                                          |
| ---- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 0    | The run completed, also when names need manual review                                                                                                                                                                                                                                                                            |
| 1    | The run stopped on an uncaught exception                                                                                                                                                                                                                                                                                         |
| 2    | Usage error, before any file is changed: a missing path, a file that is not `.py`, an invalid `--py`, an unknown or impossible rule (see *Rules*), a missing `--exclude` path or `--report` directory, or a `--report` path that is a directory, a `.py` file, a link to a file of the project or on another drive than `<path>` |
| 3    | At least one file raised an exception (see `ERRORS`)                                                                                                                                                                                                                                                                             |

## Change considerations

See *Extension points* in [Refactoring recipes](../../developer/modules/recipes.md).
