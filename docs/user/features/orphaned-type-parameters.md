<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Orphaned type parameters { #feature-orphaned-type-parameters }

**Stable ID:** `FEATURE-ORPHANED-TYPE-PARAMETERS`

## User-facing summary

Removes orphaned type parameters: module-level declarations of a `TypeVar`, `ParamSpec` or `TypeVarTuple` that nothing in the project uses.
Such a declaration stays behind when a function gets [PEP 695](https://peps.python.org/pep-0695/) type parameters of its own,
for example with [Convert type parameters](convert-type-parameters.md) or `ruff` rule UP047.
`ruff` rule PYI018 finds only orphaned declarations with a private name, such as `_T`.
The recipe finds the declarations with [pattern matching](pattern-matching.md).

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
- The project of that file: a directory with every file that can use the declarations, such as the root of the repository.
  Without it, nothing is removed.
  Stub files (`.pyi`) are searched too.
  Hidden directories, `venv` and `__pycache__` are not.

## Outputs / effects

- Each orphaned declaration is removed, with the comment on its line.
  A comment above it stays, because it can be about the next statement too.
- A declaration that only removed declarations of the same file use is removed too, such as `T` when `U = TypeVar("U", default=T)` goes.
- The imports stay, also when nothing uses them any more.
    `ruff` rule F401 removes them.
- The file is changed in place.
    The other files of the project are only read.

### Known limitations

- A decorator or parameter default of a function can read the module-level name
  while the function has a type parameter with the same name. libcst's scope analysis takes it for the type parameter,
  so the declaration is removed and the file raises a `NameError`:

    ```python
    T = TypeVar("T")


    def f[T](x=T): ...
    ```

- Another file can build the name at run time, as in `getattr(shapes, prefix + "T")`.
    That is not seen as a use.

- A dict can map the name to one module of the project, while `getattr` reads it from another.
    With `{"T": "pkg.circles"}`, `getattr(shapes, name)` for each name in the dict is not seen as a use of `T` in `shapes.py`.

- Another project can import the name.
    Only a declaration that is in `__all__` is kept for that.

- `typing.TypeVar("T")`, `T: TypeVar = TypeVar("T")` and a declaration inside a block, such as an `if`, are left alone.

## Constraints

An orphaned declaration stays when removing it can break code.
The recipe records the reason for each of them.

### Exported with `__all__` { #feature-orphaned-type-parameters-exported-with-all }

A statement with `__all__` has the name in a string, so another project can import it:

```python
__all__ = ["T"]
```

**What to do:** remove the name from `__all__` if no other project needs it, and run the recipe again.

### Maybe used in a string { #feature-orphaned-type-parameters-maybe-used-in-string }

Another string in the file has the name as a word.
It can be a type that is written as a string:

```python
Items: TypeAlias = "list[T]"
```

Docstrings and comments do not count.
A string annotation in a function with its own `T`, as in `def f[T](x: "list[T]")`, does count, although it does not use the declaration.

**What to do:** check what the string means, and remove the declaration by hand if it is not a use.

### No project given { #feature-orphaned-type-parameters-no-project-given }

The recipe has no project, so it cannot tell whether another file uses the declaration.

**What to do:** give the recipe the project, as [Typing modernisation](typing-modernisation.md) does.

### Maybe used in another file { #feature-orphaned-type-parameters-maybe-used-in-other-file }

Another file of the project can use the declaration.
The recipe keeps it in doubt.
For `T` in `shapes.py`, each of these counts:

- an import of `T` or `*` from any module whose last part is `shapes`, such as `from pkg.shapes import T`;
- an attribute `T` of any object, such as `shapes.T`, also in a string such as `"shapes.T"`;
- the string `"T"` in a file that calls `getattr`, unless it is part of a declaration such as `T = TypeVar("T")`,
  or a dict maps it to another module of the project, written with a dot, as in `{"T": "pkg.circles"}`;
- the word `T` or an `import *` in a file that cannot be parsed.

**What to do:** remove unused imports first with `ruff` rule F401, since an import counts even when nothing uses it.

### Other code on the same line { #feature-orphaned-type-parameters-other-code-on-same-line }

A semicolon separates the declaration from another statement:

<!-- fmt:off -->

```python
T = TypeVar("T"); x = 1
```

<!-- fmt:on -->

**What to do:** put each statement on its own line, as `ruff format` does, and run the recipe again.

### Constructor not from `typing` { #feature-orphaned-type-parameters-constructor-not-from-typing }

`TypeVar`, `ParamSpec` or `TypeVarTuple` is not certainly the one from `typing` or `typing_extensions`.
It is a function of the file or of another module, for example, or it comes from `from typing import *` or a `lazy` import.

**What to do:** import the constructor by its name, or remove the declaration by hand.

### Argument runs code { #feature-orphaned-type-parameters-argument-runs-code }

An argument calls something, unpacks something with `*` or `**`, or binds a name.
Without the declaration, that no longer happens:

```python
T = TypeVar("T", bound=register(Shape))
```

Square brackets, as in `bound=Box[int]`, do not count: they are taken for a type.

**What to do:** remove the declaration by hand if nothing needs the effect of the argument.

### File has a byte order mark { #feature-orphaned-type-parameters-file-has-byte-order-mark }

The file starts with a UTF-8 byte order mark.

**What to do:** save the file as UTF-8 without a byte order mark, and run the recipe again.

## Related concepts

- [Type parameters](../concepts/type-parameters.md)
- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/recipes/test_remove_orphaned_type_parameters.py`
- `test/project/test_python_project.py`
- `test/project/test_project_scanner.py`
- `test/recipes/test_typing_recipe_properties.py`

## Implemented by code modules

- [Typing recipes](../../developer/modules/typing-recipes.md)
- `src/renaissance/recipes/remove_orphaned_type_parameters.py`
- `src/renaissance/recipes/type_parameter_rules.py`
- `src/renaissance/recipes/type_variable_declarations.py`
- `src/renaissance/project/python_project.py`
- `src/renaissance/project/project_scanner.py`

## API entry points

```python
from pathlib import Path

from renaissance.project.python_project import PythonProject
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters

recipe = RemoveOrphanedTypeParameters(Path("my_project/pkg/shapes.py"))
recipe.project = PythonProject(Path("my_project"))
recipe.run()
```

`recipe.outcomes` then tells for each orphaned declaration whether it was removed, and why not.
`cli.py refactor` gives the recipe no project, so it removes nothing.
The command of [Typing modernisation](typing-modernisation.md) does, and runs the recipe as its `orphans` rule.

## Change considerations

See `RemoveOrphanedTypeParameters` in [Typing recipes](../../developer/modules/typing-recipes.md).
