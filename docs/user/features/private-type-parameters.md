<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Private type parameters { #feature-private-type-parameters }

**Stable ID:** `FEATURE-PRIVATE-TYPE-PARAMETERS`

## User-facing summary

Drops the leading underscore from a [PEP 695](https://peps.python.org/pep-0695/) type parameter, such as `_T`, and from every use it binds.
A type parameter is local to its function or class, so it needs no underscore to be private.
`ruff` rule UP049 does this too, but together with UP047 it can leave the uses
as `_T` ([astral-sh/ruff#21004](https://github.com/astral-sh/ruff/issues/21004)).
The recipe finds the type parameters with [pattern matching](pattern-matching.md).

**Before:**

```python
from typing import TypeVar

_T = TypeVar("_T")


class Box[_T]:
    def put[_U](self, key: _U, value: "list[_T]") -> _U: ...


def first(items: list[_T]) -> _T: ...
```

**After:**

```python
from typing import TypeVar

_T = TypeVar("_T")


class Box[T]:
    def put[U](self, key: U, value: "list[T]") -> U: ...


def first(items: list[_T]) -> _T: ...
```

## Inputs

A `.py` file with PEP 695 type parameters, which need Python 3.12 or later.

## Outputs / effects

- A type parameter of a `def`, `async def` or `class` whose name starts with `_` loses its leading underscores, nested definitions included.
  `TypeVar`, `ParamSpec` (`**_P`) and `TypeVarTuple` (`*_Ts`) are renamed alike.
- Every use the type parameter binds is renamed: in the signature, the body, the bound or default of a type parameter, and nested functions.
  A module-level name with the same name, such as `_T = TypeVar("_T")`, and its uses stay.
- Inside a string annotation only the name is renamed: `"mod._T | _T"` becomes `"mod._T | T"`.
- The file is changed in place.

### Known limitations

- Type parameters of a `type` statement (`type A[_T] = list[_T]`) are not renamed.
- A use that spells the name differently is not renamed, although Python reads both as the same name.
  An example is `_K` with a full-width `K`.
  Such a spelling of the new name is not seen either, so a name that is already in use can get a second meaning.
  In both cases the code can stop working, because libcst does not normalise names
  ([Instagram/LibCST#1514](https://github.com/Instagram/LibCST/issues/1514)).

## Constraints

The private type parameters of a definition all keep their underscore when one of them cannot be renamed.
The recipe records the reason for each of them.

### New name not free { #feature-private-type-parameters-new-name-not-free }

Dropping the underscore would clash:

- the new name is not a valid name: `_` would become empty, `_class` would become `class`;
- the new name would appear twice in the brackets, as in `def f[_T, T]`;
- the new name is already used in the definition: it is read there, declared `global` or `nonlocal`, or it names a parameter,
  import or nested definition, for example;
- another name in the definition differs only in its leading underscores, such as `__T` next to `_T`.

Renaming `_T` here would make `return T` return the type parameter instead of the module-level `T`:

```python
T = 1


def f[_T](x: _T) -> _T:
    return T
```

**What to do:** rename the other name, or rename the type parameter by hand.

### Use cannot be rewritten { #feature-private-type-parameters-use-not-renameable }

A string in the definition uses the old name, and the recipe cannot rewrite it safely:

- it is not a plain one-line string, but split over concatenated strings, or with a prefix or an escape;
- it holds another string with the old name, as in `"list['_T']"`;
- it binds the old name itself, as in `"(lambda _T: _T)(int)"`;
- it is not an annotation or an argument of `cast`, as in the bound of `def f[_T, _U: "list[_T]"]`.

<!-- fmt:off -->

```python
def f[_T](x: "list[" "_T]") -> _T: ...
```

<!-- fmt:on -->

**What to do:** write the annotation as one string, or without quotes, and run the recipe again.

A string that holds an expression counts as a use of the names in it, because the recipe cannot tell an ordinary string from a type.
`print("T")` in the body of `def f[_T]` therefore keeps the underscore too, as a new name that is not free.

### Read by a decorator or default { #feature-private-type-parameters-read-by-decorator-or-default }

A decorator or parameter default reads the old name, as in `@register(_T)` or `y=_T`.
Python evaluates decorators and defaults outside the scope of the type parameters
([Generic functions](https://docs.python.org/3/reference/compound_stmts.html#generic-functions)),
so that `_T` is another name, but libcst's scope analysis places them inside and reports them
as uses of the type parameter ([Instagram/LibCST#1505](https://github.com/Instagram/LibCST/issues/1505)).

```python
_T = 1


@register(_T)
def f[_T](x: _T) -> _T: ...
```

**What to do:** rename the type parameter by hand.

### File has a byte order mark { #feature-private-type-parameters-file-has-byte-order-mark }

An edit in a file that starts with a UTF-8 byte order mark would change the wrong text.

**What to do:** save the file without the mark and run the recipe again.

## Related concepts

- [Type parameters](../concepts/type-parameters.md)
- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/recipes/test_private_type_parameter_check.py`
- `test/python/ast/test_python_cst_names.py`
- `test/recipes/test_typing_recipe_properties.py`

## Implemented by code modules

- [Typing recipes](../../developer/modules/typing-recipes.md)
- `src/renaissance/recipes/private_type_parameter_check.py`
- `src/renaissance/recipes/type_parameter_rules.py`
- `src/renaissance/integrations/python/ast/cst_names.py`

## API entry points

```shell
python src/rejuvenation/cli.py refactor PrivateTypeParameterCheck [FILE]
```

Without `FILE`, every Python source under the working directory is processed, except in hidden directories, `venv` and `__pycache__`.

The command of [Typing modernisation](typing-modernisation.md) runs the recipe on a project as its `private-names` rule.

## Change considerations

See `PrivateTypeParameterCheck` in [Typing recipes](../../developer/modules/typing-recipes.md).
