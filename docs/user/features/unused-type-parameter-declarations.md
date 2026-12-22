<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Unused type parameter declarations { #feature-unused-type-parameter-declarations }

**Stable ID:** `FEATURE-UNUSED-TYPE-PARAMETER-DECLARATIONS`

## User-facing summary

Removes a module-level `TypeVar`, `ParamSpec` or `TypeVarTuple` that nothing in the project uses. Such a declaration
stays behind when a function gets [PEP 695](https://peps.python.org/pep-0695/) type parameters of its own, for example
with `ruff` rule UP047. `ruff` rule PYI018 finds only unused declarations with a private name, such as `_T`. The recipe
finds the declarations with [pattern matching](pattern-matching.md).

**Before:**

```python
from typing import ParamSpec, TypeVar

T = TypeVar("T")  # the element type
P = ParamSpec("P")
KeyT = TypeVar("KeyT")


def first[T](items: list[T]) -> T:
    return items[0]


def lookup(items: dict[KeyT, int], key: KeyT) -> int:
    return items[key]
```

**After:**

```python
from typing import ParamSpec, TypeVar

KeyT = TypeVar("KeyT")


def first[T](items: list[T]) -> T:
    return items[0]


def lookup(items: dict[KeyT, int], key: KeyT) -> int:
    return items[key]
```

## Inputs

- A `.py` file.
- The project of that file: a directory with every file that can use the declarations, such as the root of the
  repository. Without it, nothing is removed.

## Outputs / effects

- Each unused declaration is removed, with the comment on its line. A comment above it stays, because it can be about
  the next statement too.
- The imports stay, also when nothing uses them any more. `ruff` rule F401 removes them.
- The file is changed in place. The other files of the project are only read.

### Known limitations

- A decorator or parameter default of a function can read the module-level name while the function has a type parameter
  with the same name. libcst's scope analysis takes it for the type parameter
  ([Instagram/LibCST#1505](https://github.com/Instagram/LibCST/issues/1505)), so the declaration is removed and the file
  raises a `NameError`:

    ```python
    T = TypeVar("T")


    def f[T](x=T): ...
    ```

- A file that starts with a UTF-8 byte order mark is corrupted: `T = TypeVar("T")` followed by `x = 1` becomes `T == 1`
  ([issue 153](https://github.com/TNO/Renaissance.Py/issues/153)).

- A name that another file has only in a string, as in `getattr(shapes, "T")`, is not a use.

- Another project can import the name. Only a declaration that is in `__all__` is kept for that.

- `typing.TypeVar("T")`, `T: TypeVar = TypeVar("T")` and a declaration inside a block, such as an `if`, are left alone.

## Constraints

An unused declaration stays when removing it can break code. The recipe records the reason for each of them.

### Named in a string { #feature-unused-type-parameter-declarations-named-in-string }

A string in the file has the name as a word. It can be an export, or a type that is written as a string:

```python
__all__ = ["T"]
Items: TypeAlias = "list[T]"
```

Docstrings and comments do not count. A string annotation in a function with its own `T`, as in
`def f[T](x: "list[T]")`, does count, although it does not use the declaration.

**What to do:** check what the string means, and remove the declaration by hand if it is not a use.

### Project unknown { #feature-unused-type-parameter-declarations-project-unknown }

The recipe has no project, so it cannot tell whether another file uses the declaration.

**What to do:** give the recipe the project.

### Imported elsewhere in the project { #feature-unused-type-parameter-declarations-imported-elsewhere }

Another file of the project can use the declaration. The recipe keeps it in doubt. For `T` in `shapes.py`, each of these
counts:

- an import of `T` or `*` from any module whose last part is `shapes`, such as `from pkg.shapes import T`;
- an attribute `T` of any object, such as `shapes.T`;
- the word `T` or an `import *` in a file that cannot be parsed.

**What to do:** remove unused imports first with `ruff` rule F401, since an import counts even when nothing uses it.

### Shares its line { #feature-unused-type-parameter-declarations-shares-its-line }

A semicolon separates the declaration from another statement:

<!-- fmt:off -->

```python
T = TypeVar("T"); x = 1
```

<!-- fmt:on -->

**What to do:** put each statement on its own line, as `ruff format` does, and run the recipe again.

## Related concepts

- [Type parameters](../concepts/type-parameters.md)
- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/recipes/test_remove_orphaned_type_parameters.py`
- `test/project/test_python_project.py`

## Implemented by code modules

- [Typing recipes](../../developer/modules/typing-recipes.md)
- `src/renaissance/recipes/remove_orphaned_type_parameters.py`
- `src/renaissance/recipes/type_parameter_rules.py`
- `src/renaissance/project/python_project.py`

## API entry points

```python
from pathlib import Path

from renaissance.project.python_project import PythonProject
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters

recipe = RemoveOrphanedTypeParameters(Path("my_project/pkg/shapes.py"))
recipe.project = PythonProject(Path("my_project"))
recipe.run()
```

`recipe.outcomes` then tells for each unused declaration whether it was removed, and why not. `cli.py refactor` gives
the recipe no project, so it removes nothing.

## Change considerations

See `RemoveOrphanedTypeParameters` in [Typing recipes](../../developer/modules/typing-recipes.md).
