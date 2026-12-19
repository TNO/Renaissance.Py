<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# PEP 695 type parameters { #feature-pep-695-type-parameters }

**Stable ID:** `FEATURE-PEP-695-TYPE-PARAMETERS`

## User-facing summary

Rewrites legacy [type parameter](../concepts/type-parameters.md) declarations (`TypeVar`, `ParamSpec` and
`TypeVarTuple`) to [PEP 695](https://peps.python.org/pep-0695/) syntax across a project. `ruff`'s `UP047` only does
part of this: it skips nested functions and (outside preview) `default=`, and keeps the old declaration.

**Before:**

```python
# shapes.py
from typing import TypeVar

T = TypeVar("T", bound=int)


def first(items: list[T]) -> T: ...
```

**After:** `shapes.py` holds `def first[T: int](items: list[T]) -> T: ...`, and no longer declares `T`.

A file that imports `T` from another project file is converted from that file's declaration:

```python
# main.py, before
from shapes import T


def last(items: list[T]) -> T: ...
```

**After:** `main.py` holds `def last[T: int](items: list[T]) -> T: ...`. The `ruff-imports` rule of the migration CLI
then removes `from shapes import T`, and the declaration in `shapes.py` goes once no file uses it.

Two recipes run in this order, each a rule of the [migration CLI](typing-modernisation.md), named in brackets:

1. **Convert** (`pep695`, `ConvertTypeParameters`). Every function whose signature uses a type parameter declared in its
   file, or imported with a top-level `from shapes import T`, gets its own `[T]`, with bound, constraints and
   `default=` (`def f[T: str = str](...)`). Arguments that type checkers do not use are dropped: `covariant=` and
   `contravariant=`, `bound=` on a `ParamSpec` or `TypeVarTuple`, an unknown keyword and a `**mapping`. A nested
   function gets no `[T]` when an enclosing function uses `T` too, and neither do methods of a class generic over `T`
   (`class Box[T]`, `Generic[T]`, `Protocol[T]`).
1. **Remove** (`orphans`, `RemoveOrphanedTypeParameters`). A module-level declaration that nothing uses any more is
   deleted, including one left behind by `ruff`'s `UP046` or `UP047`.

The CLI runs [Self type](self-type.md) before converting, since converting would give
`def copy(self: T) -> T` its own `[T]`.

## Inputs

A `.py` file whose project targets Python 3.12 or later.

The migration CLI resolves the imports of every file against `<path>`, to know which declarations other files import,
and to read the declaration of each type parameter a file imports. A file under `--exclude` is not changed. Its imports
still keep the declarations it imports, but its own declarations are not used to convert other files.

## Outputs / effects

- The file is changed in place.
- A converted function gets all its type parameters in one bracket, in declaration order with the defaulted ones
  last.

### Known limitations

The report does not explain these cases, so check the result with `git diff`. Their causes are in
[Refactoring recipes](../../developer/modules/recipes.md#non-goals).

**Can break code:**

| Input                                                                                                   | Result                                                                           |
| ------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `@cache_on(T)` or `def f(x: list[T], default=T)`                                                        | Declaration removed: `NameError` on import                                       |
| Importer with `from shapes import *`                                                                    | Declaration removed from `shapes.py`: `NameError` in the importer                |
| `__all__.append("T")` or `__all__.extend(["T"])`                                                        | Declaration removed, although it is exported                                     |
| `A: TypeAlias = "list[T]"`                                                                              | Declaration removed, while the string still names `T`                            |
| `from pkg.shapes import T`, with `<path>` above `src/`                                                  | Declaration removed: `ImportError` in the importer                               |
| Importer with `t"a" t"b"` ([LibCST#1485](https://github.com/Instagram/LibCST/issues/1485))              | Declaration removed: `ImportError` in the importer                               |
| `T = U = TypeVar("T")`                                                                                  | `U` is left undefined                                                            |
| `V = TypeVar("W")`                                                                                      | `def f(x: V) -> V` becomes `def f[W](x: V) -> V`                                 |
| `U = TypeVar("U", default=T)`, in a function that does not use `T`                                      | `def f[U = T]`, where `T` is still the module-level one                          |
| `def f(a: AnyStr, b: T)`                                                                                | `def f[T](a: AnyStr, b: T)`, which type checkers reject for mixing both syntaxes |
| `T = TypeVar("T", **options)`, with a `bound` in `options`                                              | `def f[T]`: pydantic, beartype and typeguard no longer check the bound           |
| `T = TypeVar("T", bound=Shape)` imported by a file with another `Shape`                                 | `def f[T: Shape]` uses the importer's `Shape`                                    |
| A file starting with a UTF-8 byte order mark ([#153](https://github.com/TNO/Renaissance.Py/issues/153)) | Code corrupted, file listed under `ERRORS`                                       |
| `T = TypeVar("T"); x = 1`                                                                               | Invalid syntax written, file listed under `ERRORS`                               |

**Cosmetic or operational:**

| Case                                                                                                | Result                                                                                                                                                                 |
| --------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `T = typing.TypeVar("T")`                                                                           | Not recognised, the file counts as clean                                                                                                                               |
| `X = TypeVar(name)`                                                                                 | File listed under `ERRORS`, nothing changed                                                                                                                            |
| `Unpack[Ts]`                                                                                        | Left as it is. `ruff`'s `UP044` rewrites it to `*Ts` (see [Rejected recipes](../../developer/modules/rejected-recipes.md))                                             |
| Comment lines above a removed declaration                                                           | Left behind ([#189](https://github.com/TNO/Renaissance.Py/issues/189))                                                                                                 |
| An existing type parameter bracket split over lines                                                 | Rebuilt on one line, without its comments                                                                                                                              |
| `from shapes import T as U`, or `shapes.T`, or an import inside a block such as `if TYPE_CHECKING:` | Not converted, the file counts as clean                                                                                                                                |
| A project whose `ruff` `target-version` is 3.14 or later                                            | `from shapes import T` stays after the conversion, and so does the declaration in `shapes.py` ([astral-sh/ruff#30449](https://github.com/astral-sh/ruff/issues/30449)) |

## Constraints

Each case below stops one change. The migration CLI's report lists it under `NEEDS MANUAL REVIEW`, with the message
given in *Constraints* of [Typing modernisation](typing-modernisation.md).

### PEP 696 version gate { #feature-pep-695-type-parameters-pep696-version-gate }

A `default=` needs Python 3.13 ([PEP 696](https://peps.python.org/pep-0696/)). Below that, the declaration and the
functions using it are not converted, since dropping the default would change what type checkers infer.

```python
T = TypeVar("T", default=int)


def first(items: list[T]) -> T: ...
```

With `--py 3.13` this becomes `def first[T = int](items: list[T]) -> T: ...`. With `--py 3.12` the file is unchanged.

**What to do:** run again with `--py 3.13` if the project supports it. Otherwise keep the declaration.

### Shares a function with a refused one { #feature-pep-695-type-parameters-shares-function-with-unconvertible }

A function cannot mix `[...]` type parameters with legacy ones
([PEP 695](https://peps.python.org/pep-0695/#compatibility-with-traditional-typevars)), so a function that uses a
refused declaration keeps all its type parameters legacy.

```python
P = ParamSpec("P", default=[int])
Ts = TypeVarTuple("Ts")


def run(func: Callable[P, tuple[*Ts]]) -> Callable[P, tuple[*Ts]]: ...
```

With `--py 3.12`, `P` is reported for its own reason, and `Ts` for this one. Functions that use `Ts` without `P`
are still converted.

**What to do:** fix the refused declaration as its section describes, and run the tool again.

### Exported via `__all__` { #feature-pep-695-type-parameters-declared-type-parameter-exported }

`T` is in its file's `__all__`, so it is public API. The functions are converted and the declaration stays:

```python
__all__ = ["T", "first"]

T = TypeVar("T")


def first[T](items: list[T]) -> T: ...
```

`__all__ += ["T"]` is read too, `__all__.append(...)` is not.

**What to do:** remove `T` from `__all__`, which breaks code that imports it, and run the tool again.

### Only used inside a generic class { #feature-pep-695-type-parameters-used-in-generic-class }

Every function using `T` is a method of a class generic over `T`, so there is nothing to convert.

```python
T = TypeVar("T")


class Box(Generic[T]):
    def get(self) -> T: ...
```

A standalone function that also uses `T` is converted, and `T` is then listed both as modified and for review.

**What to do:** run `ruff check --select UP046 --fix --unsafe-fixes` with `target-version` 3.12 or higher, which
rewrites `class Box(Generic[T]):` to `class Box[T]:`, and run the tool again. `UP046` leaves `Protocol[T]` and other
bases alone, so write `class Box[T](MutableSet[T]):` by hand.

### Imported by another project file { #feature-pep-695-type-parameters-imported-elsewhere-in-project }

Another file of the project imports `T` from this module, or reads it as `shapes.T`, so `T` stays. This is only
checked when a directory is passed, and not for an `import *` of this module. It applies in two cases:

- **The declaring file.** The importing file keeps using `T`: it was refused, or it only uses `T` in a class generic
  over it. The functions of the declaring file are still converted.
- **An importing file that others import `T` from.** `main.py` imports `T` from `shapes.py`, and `third.py` imports
  it from `main.py`. Converting `main.py` would remove its import, and break `third.py`, so `main.py` is left as it is.

```python
# box.py
from typing import Generic

from shapes import T


class Box(Generic[T]): ...
```

Here `shapes.py` keeps `T` for `box.py`, and is listed for review.

**What to do:** nothing if `T` is shared on purpose. Otherwise convert or change the files that import it, and run the
tool again.

### Type name not in the importing file { #feature-pep-695-type-parameters-type-name-not-in-importer }

The importing file does not import or define a name of the declaration's bound, constraints or default when it runs.
A PEP 695 type parameter evaluates these in the importing file, so the file is left as it is. A name imported only
under `if TYPE_CHECKING:` does not count: `__bound__` or `__constraints__` would raise `NameError`.

```python
# shapes.py
from geometry import Color, Shape

T = TypeVar("T", Shape, Color)
```

```python
# main.py
from shapes import T


def first(x: T) -> T: ...
```

With `from geometry import Color, Shape` in `main.py`, this becomes `def first[T: (Shape, Color)](x: T) -> T: ...`.

**What to do:** import the missing names in the importing file, and run the tool again.

## Related concepts

- [Rewrite semantics](../concepts/rewrite-semantics.md)
- [Type parameters](../concepts/type-parameters.md)

## Verified by test modules

- `test/recipes/test_type_parameter_check.py`
- `test/recipes/test_convert_type_parameters.py`
- `test/recipes/test_type_parameter_declarations.py`
- `test/recipes/test_convert_type_parameters_variance.py`
- `test/recipes/test_remove_orphaned_type_parameters.py`
- `test/recipes/test_type_parameter_recipe_properties.py`
- `test/recipes/test_type_parameter_rules.py`
- `test/recipes/test_python_refactoring.py`
- `test/utils/test_cst_utils.py`
- `test/utils/test_import_resolution.py`
- `test/rejuvenation/test_migration_type_recipes.py`

## Implemented by code modules

- [Refactoring recipes](../../developer/modules/recipes.md)
- `src/renaissance/recipes/type_parameter_check.py`, `convert_type_parameters.py`,
  `remove_orphaned_type_parameters.py`, `type_parameter_rules.py`, `type_parameter_declarations.py`,
  `type_parameter_uses.py`, `python_refactoring.py` and `outcome.py`.
- `src/renaissance/utils/import_resolution.py` and `cst_utils.py`
- `src/rejuvenation/migration_type_recipes.py` (the migration CLI)

## API entry points

```shell
python src/rejuvenation/cli.py refactor TypeParameterCheck [FILE]
```

Without `FILE`, every Python source under the working directory is processed. `TypeParameterCheck` runs the two
recipes in order; each can also be run on its own by its class name. This way `--py` is not set, so a `default=` is
refused, a declaration that other files import is removed, and an imported type parameter is not converted.

The migration CLI runs the recipes as its `pep695` and `orphans` rules, see
[Typing modernisation](typing-modernisation.md).

## Change considerations

See *Extension points* in [Refactoring recipes](../../developer/modules/recipes.md).
