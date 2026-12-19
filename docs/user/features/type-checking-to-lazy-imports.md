<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# TYPE_CHECKING to lazy imports { #feature-type-checking-to-lazy-imports }

**Stable ID:** `FEATURE-TYPE-CHECKING-TO-LAZY-IMPORTS`

## User-facing summary

Replaces each module-level `if TYPE_CHECKING:` block that only holds imports by those imports, written as
[PEP 810](https://peps.python.org/pep-0810/) lazy imports. `ruff` has no rule for this
([astral-sh/ruff#29378](https://github.com/astral-sh/ruff/issues/29378)). The recipe finds and
rewrites the blocks with [pattern matching](pattern-matching.md).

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

A `.py` file whose project targets Python 3.15 or later. Before 3.15, `lazy` is a syntax error.

## Outputs / effects

- A block `if TYPE_CHECKING:`, `if typing.TYPE_CHECKING:` or `if False:` (the older form) is replaced by its
  imports, each with `lazy` in front and dedented to module level. An import that is already lazy keeps a single
  `lazy`.
- The file is changed in place.
- `from typing import TYPE_CHECKING` stays. `ruff check --select F401 --fix` removes it once nothing uses it. The
  migration CLI does this with its `ruff-imports` rule.
- The migration CLI reports the number of imports moved out of these blocks per file, already lazy ones included. Blocks
  that stay unchanged are not reported.

### Known limitations

- The comment on the `if` line and the comments between the `if` and its first import are lost. A comment above the
  `if`, a comment after an import and a comment between two imports are kept.
- A comment after the last import, and the lines inside the parentheses of an import that spans several lines, keep
  their indentation. The code stays valid, and `ruff format` dedents them.
- A file that starts with a UTF-8 byte order mark is not converted: parsing it raises a `SyntaxError`
  ([#153](https://github.com/TNO/Renaissance.Py/issues/153)).
- Any name `TYPE_CHECKING` is matched, also a variable of the project with that name.
- `if t.TYPE_CHECKING:` after `import typing as t` is not converted.
- A name bound by an earlier `from module import *` is not seen, so a lazy import can replace it.
- `if 0:` is converted like `if False:`, since the pattern compares values with `==`.

## Constraints

A block stays unchanged when:

- it has an `else` or `elif`;
- it holds a statement that is not an import;
- it holds a star import or a `__future__` import, which PEP 810 does not allow to be lazy;
- it is not at module level, for example inside a function or a `try`;
- it imports a name that a builtin or an earlier statement of the module already binds, also in an earlier
  `TYPE_CHECKING` block. `import a.b` binds `a`.

The last rule keeps the value of the name. Here, a lazy import would replace `None`:

```python
OrderedDict = None

if TYPE_CHECKING:
    from collections import OrderedDict
```

A lazy import still runs, when its name is first used. Under `TYPE_CHECKING`, it never ran:

- Something that evaluates annotations, such as `typing.get_type_hints`, now imports the module. A module that only
  type checkers know (`_typeshed`) then raises `ModuleNotFoundError` instead of `NameError`.
- A filter set with `sys.set_lazy_imports_filter` can make a lazy import eager. Such a module then fails at the import
  line.

## Related concepts

- [Rewrite semantics](../concepts/rewrite-semantics.md)

## Verified by test modules

- `test/recipes/test_type_checking_to_lazy.py`
- `test/rejuvenation/test_migration_type_recipes.py`

## Implemented by code modules

- [Refactoring recipes](../../developer/modules/recipes.md)
- `src/renaissance/recipes/type_checking_to_lazy.py`
- `src/rejuvenation/migration_type_recipes.py` (the migration CLI)

## API entry points

```shell
python src/rejuvenation/cli.py refactor TypeCheckingToLazy [FILE]
```

Without `FILE`, every Python source under the working directory is processed, except in hidden directories, `venv` and
`__pycache__`.

The [migration CLI](typing-modernisation.md) runs the recipe as its `lazy-imports` rule, after the type parameter
rules, when `--py` is 3.15 or higher:

```shell
python src/rejuvenation/migration_type_recipes.py <path> --py 3.15
```

## Change considerations

See `TypeCheckingToLazy` in [Refactoring recipes](../../developer/modules/recipes.md).
