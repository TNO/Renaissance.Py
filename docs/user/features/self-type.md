<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Self type { #feature-self-type }

**Stable ID:** `FEATURE-SELF-TYPE`

## User-facing summary

Replaces a `TypeVar` that annotates `self` or `cls` of a method, and is its return type, by
[PEP 673](https://peps.python.org/pep-0673/) `Self`. Both a module-level `TypeVar` and a type parameter of the method
are converted. `ruff` rule PYI019 reports these methods, but has no fix when `Self` is only imported under
`if TYPE_CHECKING:`. The recipe finds the methods with [pattern matching](pattern-matching.md).

**Before:**

```python
from typing import TypeVar

T = TypeVar("T", bound="Shape")


class Shape:
    def scale(self: T, factor: float) -> T:
        return self

    def rename[S](self: S, name: str) -> S:
        return self
```

**After:**

```python
from typing import Self
from typing import TypeVar

T = TypeVar("T", bound="Shape")


class Shape:
    def scale(self, factor: float) -> Self:
        return self

    def rename(self, name: str) -> Self:
        return self
```

## Inputs

A `.py` file whose project targets Python 3.11 or later, where `typing.Self` exists.

## Outputs / effects

- A method `def f(self: T, ...) -> T`, a class method `def f(cls: type[T], ...) -> T` and `__new__(cls: type[T], ...)`
  are converted, also with `"T"` in place of `T`.
- `self` or `cls` loses its annotation. `T` in every other annotation of the signature becomes `Self`, also inside a
  subscript such as `list[T]`. Default values and parameter names stay as they are.
- A type parameter `T` of the method is removed from its brackets: `def pair[T, U](self: T, other: U) -> T` becomes
  `def pair[U](self, other: U) -> Self`. Without other type parameters the brackets go.
- A declaration `T = TypeVar(...)` stays, also when nothing uses it any more.
- `Self` is written:
    - as `Self` when it is imported from `typing` or `typing_extensions` at module level;
    - as `"Self"` when it is only imported under `if TYPE_CHECKING:` and the module has no
      `from __future__ import annotations`: `def copy(self) -> "Self"`. Python 3.12 and 3.13 evaluate annotations
      when they define a function, so `Self` would raise `NameError`;
    - as `Self` with `from typing import Self` added when it is not imported. The import goes before the first
      module-level import, after a docstring and `from __future__` imports, or before the first statement when there
      is no import. `ruff check --select I001 --fix` merges it with the other `typing` imports.
- The file is changed in place.

### Known limitations

- A method with a decorator other than `@classmethod`, such as `@overload` or `@property`, and an `async def` are
  not converted.
- A `TypeVar` imported from another file is not converted.
- `T = typing.TypeVar(...)` is not read as a declaration.
- A method that returns `self` with the class as return type (`-> Shape`) is not converted. With `Self`, a call on a
  subclass returns the subclass, which can break a caller: `[Circle().scale()]` becomes a `list[Circle]`, which
  cannot be assigned to a `list[Shape]`.
- A class is recognised as a metaclass when it inherits from `type`, `ABCMeta`, `EnumMeta` or `EnumType`, directly or
  through classes in the same file. A metaclass that inherits from another imported metaclass is not recognised.
- When other type parameters stay, their brackets are written on one line, without the comments and line breaks
  inside them.

## Constraints

A method stays unchanged when:

- it is not directly in a class body, or is a static method;
- its class is a metaclass or is generic over `T`, as in `class Box(Generic[T])` or `class Box[T]`;
- a class or function around it binds the name `T`, such as a `T = TypeVar(...)` in the class body;
- the `TypeVar` has constraints, a keyword other than `bound`, or a bound that is not the class or one of its bases;
- the type parameter has constraints (`[T: (A, B)]`), a default (`[T = Shape]`), is a `*T` or `**T`, or is used by
  another type parameter (`[T, U: list[T]]`);
- `T` is used in the body, or in a string with more than its name, as in `"list[T]"`;
- `T` is a value in an annotation, as in `Literal["T"]` or `Annotated[int, "T"]`;
- the module binds a name `Self` that is not `typing`'s, also as a type parameter (`class Shape[Self]`).

A constrained `TypeVar` gives a subclass the type of its constraint, and `Self` does not. Here `C().copy()` is an `A`;
with `Self` it would be a `C`:

```python
class B: ...


T = TypeVar("T", "A", B)


class A:
    def copy(self: T) -> T:
        return self


class C(A): ...
```

`T` in the body is refused because the body runs: with `Self` only imported under `TYPE_CHECKING`,
`cast(Self, self)` raises `NameError`.

## Related concepts

- [Type parameters](../concepts/type-parameters.md)
- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/recipes/test_self_type.py`

## Implemented by code modules

- [Refactoring recipes](../../developer/modules/recipes.md)
- `src/renaissance/recipes/self_type.py`

## API entry points

```shell
python src/rejuvenation/cli.py refactor SelfType [FILE]
```

Without `FILE`, every Python source under the working directory is processed.

## Change considerations

See `SelfType` in [Refactoring recipes](../../developer/modules/recipes.md).
