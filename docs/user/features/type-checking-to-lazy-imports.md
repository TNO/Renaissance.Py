<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# TYPE_CHECKING to lazy imports { #feature-type-checking-to-lazy-imports }

**Stable ID:** `FEATURE-TYPE-CHECKING-TO-LAZY-IMPORTS`

## User-facing summary

Replaces each module-level `if TYPE_CHECKING:` block that only holds imports by those imports,
written as [PEP 810](https://peps.python.org/pep-0810/) lazy imports.
`ruff` has no rule for this ([astral-sh/ruff#29378](https://github.com/astral-sh/ruff/issues/29378)).
The recipe finds and rewrites the blocks with [pattern matching](pattern-matching.md).

**Before:**

```python
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path
```

**After:**

```python
from typing import TYPE_CHECKING

lazy from collections.abc import Callable
lazy from pathlib import Path
```

## Inputs

A `.py` file whose project targets Python 3.15 or later.
Before 3.15, `lazy` is a syntax error.

## Outputs / effects

- A block `if TYPE_CHECKING:`, `if typing.TYPE_CHECKING:` or `if False:` (the older form) is replaced by its imports,
  each with `lazy` in front and dedented to module level.
  An import that is already lazy keeps a single `lazy`.
- If other code stands above the block, such as a function, the imports move to the top of the module.
  They come below the last import there, or below the docstring if there is none.
  Otherwise `ruff` would report them as E402.
- The file is changed in place.
- `from typing import TYPE_CHECKING` stays.
    `ruff check --select F401 --fix` removes it once nothing uses it.

### Known limitations

- The comment on the `if` line and the comments between the `if` and its first import are lost.
  A comment above the `if`, a comment after an import and a comment between two imports are kept.
- A comment above the `if` stays in its place when the imports move.
- A comment after the last import, and the lines inside the parentheses of an import that spans several lines, keep their indentation.
  The code stays valid, and `ruff format` dedents them.
- Any name `TYPE_CHECKING` is matched, also a variable of the project with that name.
- `if t.TYPE_CHECKING:` after `import typing as t` is not converted.
- A name bound by an earlier `from module import *` is not seen, so a lazy import can replace it.
- Code between the top of the module and the old place of the block can now find the names.
  If it evaluates annotations, as a Pydantic model does, it can load the module at once.
- The recipe does not check whether a module exists, see [When to keep the block](#feature-type-checking-to-lazy-imports-keep-block).

## Constraints

A block stays unchanged when:

- the file starts with a UTF-8 byte order mark;
- it has an `else` or `elif`;
- it holds a statement that is not an import;
- it holds a star import or a `__future__` import, which PEP 810 does not allow to be lazy;
- it is not at module level, for example inside a function or a `try`;
- it imports a name that a builtin or an earlier statement of the module already binds, also in an earlier `TYPE_CHECKING` block.
  `import a.b` binds `a`.

The recipe records the reason for each import directly in a block at module level.
An import inside another statement of the block, such as an `if`, is not recorded.

The last rule keeps the value of the name.
Here, a lazy import would replace `None`:

```python
OrderedDict = None

if TYPE_CHECKING:
    from collections import OrderedDict
```

### When to keep the block { #feature-type-checking-to-lazy-imports-keep-block }

Under `TYPE_CHECKING`, an import never runs.
A lazy import runs when its name is first used, for example when `typing.get_type_hints` evaluates an annotation.
So keep the block when the module cannot be imported at runtime:

- only type checkers know it, such as `_typeshed`;
- it belongs to a dependency that is not always installed;
- it does not exist, for example in a test that needs a type that cannot be found.

```python
if TYPE_CHECKING:
    from _typeshed import SupportsRead


def load(file: SupportsRead[str]) -> str: ...
```

With a lazy import, `typing.get_type_hints(load)` raises `ModuleNotFoundError` instead of `NameError`.
A filter set with `sys.set_lazy_imports_filter` can make the import eager, and then the file itself fails to import.

The recipe converts these blocks too.
**What to do:** put the block back by hand, or leave out the file with `--exclude` of [Typing modernisation](typing-modernisation.md).

## Related concepts

- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/recipes/test_type_checking_to_lazy.py`
- `test/recipes/test_python_refactoring.py`
- `test/recipes/test_typing_recipe_properties.py`

## Implemented by code modules

- [Typing recipes](../../developer/modules/typing-recipes.md)
- `src/renaissance/recipes/type_checking_to_lazy.py`
- `src/renaissance/recipes/import_edits.py`
- `src/renaissance/recipes/type_parameter_rules.py`
- `src/renaissance/recipes/python_refactoring.py`
- `src/renaissance/integrations/python/ast/cst_names.py`

## API entry points

```shell
python src/rejuvenation/cli.py refactor TypeCheckingToLazy [FILE]
```

Without `FILE`, every Python source under the working directory is processed, except in hidden directories, `venv` and `__pycache__`.

After `run()`, `recipe.outcomes` tells for each import directly in a module-level block whether it was made lazy, and why not.

The command of [Typing modernisation](typing-modernisation.md) runs the recipe on a project as its `lazy-imports` rule.

## Change considerations

See `TypeCheckingToLazy` in [Typing recipes](../../developer/modules/typing-recipes.md).
