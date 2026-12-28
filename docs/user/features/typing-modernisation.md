<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Typing modernisation { #feature-typing-modernisation }

**Stable ID:** `FEATURE-TYPING-MODERNISATION`

## User-facing summary

One command that runs all typing recipes on a project, one after another, and cleans up after them with `ruff`:

```shell
python -m rejuvenation.migration_type_recipes ./my_project --py 3.12
```

**Before:**

```python
from typing import TypeVar

_T = TypeVar("_T")


def first(items: list[_T]) -> _T:
    return items[0]
```

**After:**

```python
def first[T](items: list[T]) -> T:
    return items[0]
```

## Inputs

| Argument          | Meaning                                                                                       |
| ----------------- | --------------------------------------------------------------------------------------------- |
| `path`            | The `.py` file or the directory to modernise                                                  |
| `--py VERSION`    | Required: the oldest Python version that the project supports, 3.12 or higher                 |
| `--select RULES`  | Run only these [rules](#feature-typing-modernisation-rules)                                   |
| `--ignore RULES`  | Do not run these rules                                                                        |
| `--exclude PATHS` | Do not change these files and directories, relative to `path`                                 |
| `--report FILE`   | Write a [report](#feature-typing-modernisation-report) to this `.md` file, and overwrite it   |

`--select`, `--ignore` and `--exclude` take one or more values, separated by commas, and can be repeated.
In a directory, hidden files and directories, `venv` and `__pycache__` are skipped, and so is a link to a file outside it.

### Rules { #feature-typing-modernisation-rules }

The rules run in this order, each on all files, because a rule can leave work for the next one:

| Rule            | Effect                                                                                               |
| --------------- | ---------------------------------------------------------------------------------------------------- |
| `self-type`     | Use `Self` in methods, see [Self type](self-type.md)                                                 |
| `pep695`        | Give functions their own type parameters, see [Convert type parameters](convert-type-parameters.md)  |
| `orphans`       | Remove declarations that nothing uses, see [Orphaned type parameters](orphaned-type-parameters.md)   |
| `private-names` | Drop the leading underscore, see [Private type parameters](private-type-parameters.md)               |
| `lazy-imports`  | From `--py 3.15`, see [TYPE_CHECKING to lazy imports](type-checking-to-lazy-imports.md)              |
| `ruff-imports`  | Remove unused imports (`F401`) and sort the imports (`I001`) of the changed files                    |
| `ruff-format`   | Format the changed files                                                                             |

The `ruff` rules use the settings of the project.
They clean up a file only where `ruff` had nothing to report before the migration, so that unrelated lines do not change.
An unused import stays when another file of the project can use its name.

## Outputs / effects

- The files are changed in place, so run the command on a clean git checkout.
- The changed and failed files are printed, with a commit message that sums up the changes.
- When a recipe fails on a file, the file gets the content from before that recipe back.
  No other recipe runs on it, and the other files are modernised as usual.
  The `ruff` rules still clean up what earlier recipes changed in it.

| Exit code | Meaning                                                                             |
| --------- | ----------------------------------------------------------------------------------- |
| 0         | Every recipe ran, also when it left something unchanged                             |
| 2         | An argument is wrong or `ruff` rejects the settings of the project; nothing changed |
| 3         | A recipe failed on at least one file, or `ruff` failed after the recipes            |

### Report { #feature-typing-modernisation-report }

The report has the commit message, and lists by rule what changed and what was left unchanged, with the reason:

````markdown
## Changed

### `pep695`

- `my_project/shapes.py`: `first`, `last` (2)

## Left unchanged

### `pep695`

- class is generic
    - `my_project/shapes.py`: `get`
````

The number after a name counts its definitions, such as overloads.
The page of each recipe explains its reasons, and what to do about them.

## Constraints

- The whole project is searched for uses of a declaration, also when `path` is one file or directory of it.
  The project is the git repository around `path`, or else the nearest directory with a `pyproject.toml`.
  Without either, it is only `path`, or the directory of the file.
- Excluded files count too: a declaration that one of them uses stays.
- Other projects are not searched.
  Use `--exclude` for a file with declarations that they import.
- When `ruff` cannot run in the project, `--ignore ruff-imports,ruff-format` runs the recipes without it.

### Known limitations

- A file that cannot be parsed counts as a user of every name in it.
  With `TypeVar` in such a file, an unused import of `TypeVar` stays in the others.
- An unused import is removed although another file reads it with `getattr`, when that file does not name the module.
  An example is a file that loads every module of a package with `pkgutil.iter_modules`.
- A file with two t-strings in a row, such as `t"a" t"b"`, fails and stays unchanged,
  because libcst cannot parse it ([Instagram/LibCST#1485](https://github.com/Instagram/LibCST/issues/1485)).
- A changed file is written back with LF line endings.

## Related concepts

- [Type parameters](../concepts/type-parameters.md)
- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/rejuvenation/test_migration_type_recipes.py`
- `test/utils/test_ruff_utils.py`
- `test/project/test_python_project.py`

## Implemented by code modules

- [Typing recipes](../../developer/modules/typing-recipes.md)
- `src/rejuvenation/migration_type_recipes.py`
- `src/rejuvenation/migration_report.py`
- `src/renaissance/utils/ruff_utils.py`
- `src/renaissance/project/python_project.py`

## API entry points

- `rejuvenation.migration_type_recipes.main`

## Change considerations

See *Migration* in [Typing recipes](../../developer/modules/typing-recipes.md).
