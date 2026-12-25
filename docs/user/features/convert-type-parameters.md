<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Convert type parameters { #feature-convert-type-parameters }

**Stable ID:** `FEATURE-CONVERT-TYPE-PARAMETERS`

## User-facing summary

Gives each function that uses a module-level `TypeVar`, `ParamSpec` or `TypeVarTuple` in its signature a type parameter of its own,
in the syntax of [PEP 695](https://peps.python.org/pep-0695/).
`ruff` rule UP047 does this too, but not for methods, nested functions, functions that already have type parameters,
or a name that is only in a string.
The recipe finds the declarations with [pattern matching](pattern-matching.md).

**Before:**

```python
from collections.abc import Callable
from typing import ParamSpec, TypeVar

T = TypeVar("T", bound=int)
P = ParamSpec("P")


class Shape:
    def largest(self, sizes: list[T]) -> T: ...


def logged(function: Callable[P, T]) -> Callable[P, T]: ...
```

**After:**

```python
from collections.abc import Callable
from typing import ParamSpec, TypeVar

T = TypeVar("T", bound=int)
P = ParamSpec("P")


class Shape:
    def largest[T: int](self, sizes: list[T]) -> T: ...


def logged[T: int, **P](function: Callable[P, T]) -> Callable[P, T]: ...
```

## Inputs

A `.py` file whose project targets Python 3.12 or later.

## Outputs / effects

The bound, constraints and default of the declaration go into the type parameter:

| Declaration                 | Type parameter    |
| --------------------------- | ----------------- |
| `TypeVar("T", bound=int)`   | `[T: int]`        |
| `TypeVar("T", int, str)`    | `[T: (int, str)]` |
| `TypeVar("T", default=int)` | `[T = int]`       |
| `ParamSpec("P")`            | `[**P]`           |
| `TypeVarTuple("Ts")`        | `[*Ts]`           |

- `covariant`, `contravariant` and `infer_variance` go, because variance has no meaning for a function.

- New type parameters follow the existing ones, in the order of their declarations.
  Those with a default come last, as Python requires.

- A nested function uses the type parameter of the function around it, and a method that of its generic class.
  It gets only the type parameters that they do not have.

- The declarations stay.
  [Orphaned type parameters](orphaned-type-parameters.md) removes those that nothing uses any more.

- The file is changed in place.

### Known limitations

- A type variable that is imported from another file is not converted, and not recognised.
  A function that uses it next to one of its own file then mixes both kinds, which type checkers reject.
  The code still runs.
- `T: TypeVar = TypeVar("T")`, `T = U = TypeVar("T")` and a declaration inside a block, such as an `if`, are not converted.
- When a function already has type parameters, its brackets are written on one line, without the comments and line breaks inside them.

## Constraints

A function stays unchanged when one of its type variables cannot be converted safely.
Type checkers reject a function with both kinds, so its other type variables stay too.
The recipe records the reason for each function.

### Default needs newer Python { #feature-convert-type-parameters-default-needs-newer-python }

A type parameter can have a default from Python 3.13
([PEP 696](https://peps.python.org/pep-0696/)), and the `min_python` attribute of the recipe is lower.
It is 3.12 by default.

**What to do:** set `min_python` to `(3, 13)` if the project supports no older version.

### Class is generic { #feature-convert-type-parameters-class-is-generic }

The class of the method is generic over all type variables that the method uses, so the method needs no type parameter of its own:

```python
class Box(Generic[T]):
    def get(self) -> T: ...
```

The same holds for `Protocol[T]` and for a generic base class, as in `class Box(Base[T])`.
The recipe does not convert the class itself.

**What to do:** nothing, or write the type parameter of the class by hand, as in `class Box[T]`.

### Uses another type variable { #feature-convert-type-parameters-uses-other-type-variable }

The signature also has a type variable that the recipe cannot convert, such as `AnyStr`,
`typing.TypeVar("V")` or one that is declared inside a class or function.
Or the default of a type variable is another type variable, which the function does not use.

**What to do:** declare that type variable at module level with `TypeVar`, or convert the function by hand.

### Name has another meaning { #feature-convert-type-parameters-name-has-other-meaning }

A type parameter reads the names in its bound, constraints and default at the function, not at the declaration.
There, a name can mean something else:

```python
T = TypeVar("T", bound="list[int]")


class Shapes:
    def list(self) -> None: ...

    def first(self, items: T) -> T: ...
```

The same holds when the file binds the name again after the declaration:

```python
T = TypeVar("T", bound=Size)
Size = str
```

**What to do:** give the two meanings different names, or convert the function by hand.

### Read by a decorator or parameter default { #feature-convert-type-parameters-read-by-decorator-or-default }

A decorator or parameter default of the function uses the type variable, as in `@register(T)`.
It would keep the declared one, while the annotations get another.

**What to do:** convert the function by hand if the two do not have to be the same object.

### Used in the body { #feature-convert-type-parameters-used-in-body }

The body of the function uses the declared object itself, as in `registry[T]`.
With a type parameter, it would get another object.
An annotation and the type of a `cast` from `typing` do not count.

**What to do:** convert the function by hand if the two do not have to be the same object.

### Type variable bound twice { #feature-convert-type-parameters-type-variable-bound-twice }

The name can have more than one value at the function, because the file assigns it again.

**What to do:** give each type variable its own name.

### Argument not supported { #feature-convert-type-parameters-argument-not-supported }

A type parameter cannot say what an argument of the declaration says, as in `ParamSpec("P", bound=int)`.
`bound=None` stays too, because `[T: None]` allows only `None`.

**What to do:** remove the argument if nothing needs it.

### Argument runs code { #feature-convert-type-parameters-argument-runs-code }

An argument calls something, unpacks something with `*` or `**`, or binds a name, as in `TypeVar("T", **options)`.

**What to do:** write the bound or constraints as types.

### Constructor not from `typing` { #feature-convert-type-parameters-constructor-not-from-typing }

`TypeVar`, `ParamSpec` or `TypeVarTuple` is not certainly the one from `typing` or `typing_extensions`.

**What to do:** import the constructor by its name.

### File has a byte order mark { #feature-convert-type-parameters-file-has-byte-order-mark }

The file starts with a UTF-8 byte order mark.

**What to do:** save the file as UTF-8 without a byte order mark, and run the recipe again.

## Related concepts

- [Type parameters](../concepts/type-parameters.md)
- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/recipes/test_convert_type_parameters.py`
- `test/recipes/test_typing_recipe_properties.py`

## Implemented by code modules

- [Typing recipes](../../developer/modules/typing-recipes.md)
- `src/renaissance/recipes/convert_type_parameters.py`
- `src/renaissance/recipes/type_variable_declarations.py`
- `src/renaissance/recipes/type_parameter_rules.py`

## API entry points

```shell
python src/rejuvenation/cli.py refactor ConvertTypeParameters [FILE]
```

Without `FILE`, every Python source under the working directory is processed.
To allow defaults, set `min_python` on the recipe:

```python
from pathlib import Path

from renaissance.recipes.convert_type_parameters import ConvertTypeParameters

recipe = ConvertTypeParameters(Path("shapes.py"))
recipe.min_python = (3, 13)
recipe.run()
```

`recipe.outcomes` then tells for each function whether it was converted, and why not.

The command of [Typing modernisation](typing-modernisation.md) runs the recipe on a project as its `pep695` rule.

## Change considerations

See `ConvertTypeParameters` in [Typing recipes](../../developer/modules/typing-recipes.md).
