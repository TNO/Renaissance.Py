<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Refactoring recipes

{ #codemod-recipes }

**Stable ID:** `CODEMOD-RECIPES`

## Responsibility

Recipes are `PythonRefactoring` subclasses that rewrite one Python file at a time, for gaps `ruff` does not fully or
safely cover. This page covers `TypeParameterCheck` and the three recipes it runs, behind
[PEP 695 type parameters](../../user/features/pep-695-type-parameters.md), `PrivateTypeParameterCheck`, the
recipe behind [Private type parameters](../../user/features/private-type-parameters.md), `TypeCheckingToLazy`, the
recipe behind [TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md), `SelfType`, the
recipe behind [Self type](../../user/features/self-type.md), and the migration CLI behind
[Typing modernisation](../../user/features/typing-modernisation.md). The feature pages describe what they change and
refuse; this page says where it is decided.

## Location

- `src/renaissance/recipes/localize_type_parameters.py`: `LocalizeTypeParameters`, which writes the localisations
  that `plan_localizations` decides.
- `src/renaissance/recipes/convert_type_parameters.py`: `ConvertTypeParameters`, which adds PEP 695 type parameters to
  the functions that use a module-level declaration.
- `src/renaissance/recipes/remove_orphaned_type_parameters.py`: `RemoveOrphanedTypeParameters`, which removes the
  declarations nothing uses.
- `src/renaissance/recipes/type_parameter_check.py`: `TypeParameterCheck`, which runs the three recipes above in order.
- `src/renaissance/recipes/type_parameter_rules.py`: the reasons a type parameter is left unconverted, and the refusal
  rules.
- `src/renaissance/recipes/type_parameter_declarations.py`: reads and rewrites a declaration (`T = TypeVar(...)`).
- `src/renaissance/recipes/type_parameter_localization.py`: decides which imported type parameters get a local
  declaration, and the imports and text that replace them.
- `src/renaissance/recipes/type_parameter_uses.py`: finds where a declared name is used.
- `src/renaissance/recipes/private_type_parameter_check.py`: `PrivateTypeParameterCheck`, which drops the leading
  underscore from the type parameters of functions and classes and from every use they bind.
- `src/renaissance/recipes/type_checking_to_lazy.py`: `TypeCheckingToLazy`, which replaces module-level
  `if TYPE_CHECKING:` import blocks by lazy imports.
- `src/renaissance/recipes/self_type.py`: `SelfType`, which replaces a `TypeVar` that annotates `self` or `cls` by
  `Self`.
- `src/renaissance/recipes/import_edits.py`: `add_future_annotations` and `add_type_checking_import`, which add an import
  to the module of any recipe on the RST backend.
- `src/renaissance/recipes/python_refactoring.py`: the base class. `outcomes` holds what the last `run()` decided
  about each subject. A recipe given a `tree` does not parse the file.
- `src/renaissance/recipes/outcome.py`: `Outcome`, one decision of a recipe: its subject, whether it changed, and why
  not.
- `src/renaissance/utils/import_resolution.py`: the eager and lazy import statements of a module (`AnyImport`,
  `AnyImportFrom`) and what they bind, the resolution of `from X import Y` to a project file, the re-anchoring of a
  relative import on another file, and `ProjectImportGraph`, the names each project file imports from the others.
- `src/renaissance/integrations/python/ast/util.py`: `bound_names`, the names an `ast` node binds, shared by
  `PrivateTypeParameterCheck` and `SelfType`.
- `src/renaissance/utils/cst_utils.py`: a module's top-level statements, the names they read or bind and the comment
  trailing a statement's line.
- `src/renaissance/utils/ruff_utils.py`: `run_ruff_import_cleanup` (`ruff check --fix --select F401,I001`) and
  `run_ruff_format` (`ruff format`), which the CLI runs on the changed files.
- `src/rejuvenation/migration_type_recipes.py`: the CLI. It turns `--select` and `--ignore` into the `Rule`s to run,
  sets the recipe attributes, orders and repeats the files with `ProjectImportGraph`, runs the phases of the selected
  rules, `TypeCheckingToLazy` and the ruff rules, and writes the report.

## Public entry points

- `LocalizeTypeParameters.run()`, `ConvertTypeParameters.run()` and `RemoveOrphanedTypeParameters.run()` each write
  their change and commit when they changed something. Each gives an `Outcome` per name it decided on, with its kind
  (`"TypeVar"`, `"ParamSpec"` or `"TypeVarTuple"`), and with an `UnsafeReason` when it refused (`outcomes_of`). A
  converted name that a generic class still uses has `USED_IN_GENERIC_CLASS` too. A name that `LocalizeTypeParameters`
  leaves imported on request, from an `--exclude` file or without the `localize` rule, is an `Outcome` that is not
  changed and has no reason.

- `TypeParameterCheck.run()` runs the three recipes in that order and passes its own attributes on. Its `outcomes` are
  theirs, in the same order.

- The CLI does not run `TypeParameterCheck`. `process_file` runs the recipes of the selected rules: `pep695` runs
  `LocalizeTypeParameters` as the `cross_file` phase and `ConvertTypeParameters` as the `converted` phase, and
  `orphans` runs `RemoveOrphanedTypeParameters` as the `orphaned` phase. It first sets these attributes:

    | Attribute                     | Recipe                         | Value                                                       |
    | ----------------------------- | ------------------------------ | ----------------------------------------------------------- |
    | `min_python`                  | `ConvertTypeParameters`        | `--py`                                                      |
    | `project_root`                | `LocalizeTypeParameters`       | `<path>`, or the file's folder for a single file            |
    | `project_wide_imported_names` | `RemoveOrphanedTypeParameters` | `ProjectImportGraph.imported_names` of the file             |
    | `ignore_localize_origins`     | `LocalizeTypeParameters`       | the absolute paths of the files under the `--exclude` paths |
    | `localize_imports`            | `LocalizeTypeParameters`       | `False` without the `localize` rule                         |

    `_by_name` groups the outcomes of each recipe by name: a name an outcome changed is `"fixed"`, a name only left
    with a reason `"unsafe"`, and a name left without a reason is ignored.

- `PythonRefactoring.process("TypeParameterCheck", file)`, used by `cli.py refactor`, sets none of these attributes.
  `min_python` stays `MIN_SUPPORTED_PYTHON`, so a `default=` is refused, and `project_wide_imported_names` stays empty,
  so a declaration that other files import is removed. Each of the three recipes can also be run on its own this way.

- `PrivateTypeParameterCheck.run()` renames every private type parameter it can and commits. Each private type
  parameter of each definition is an `Outcome` with its kind, and with an `UnsafeReason` when it keeps its underscore.
  It is run with `cli.py refactor`, and by the migration CLI for `private-names`, whose `_by_name` makes it the
  `renamed` phase of the report.

- `TypeCheckingToLazy.run()` rewrites every eligible block and commits. Each import statement of a rewritten block is
  a changed `Outcome`. It is run with `cli.py refactor`, and by the migration CLI for `lazy-imports` when `--py` is at
  least `PEP_810_MINIMUM`; the CLI reports the number of changed outcomes.

- `SelfType.run()` rewrites every eligible method and commits. Each converted method is a changed `Outcome`, named
  `Class.method`. It is run with `cli.py refactor`, and by the migration CLI for `self-type`, which reports the number
  of changed outcomes.

## Internal structure

### Common

- The three type parameter recipes use the CST backend (`PythonRefactoring[PythonCstNode]`). Each edit replaces only
  the node it changes, so formatting and comments elsewhere are kept.
- `uses_of` takes a declaration's uses from libcst's scope analysis (`referenced_by`). A use inside a string annotation
  or `cast("T", x)` counts. A `T` that a PEP 695 type parameter of an enclosing function or class declares does not.
- Files are read with universal newlines, and a modified file is written back with LF, also on the lines the recipe did
  not change. A file the recipe does not modify is not rewritten.

### Refusals

`is_safe_to_remove`, `is_safe_to_localize` and `conversion_refusal` return an `UnsafeReason` or `None`. Each reason has
a message in `UNSAFE_RULES`, which the report prints; the report links `DOCS_BASE_URL` once.

| Reason                                     | Decided by                                |
| ------------------------------------------ | ----------------------------------------- |
| `PEP696_VERSION_GATE`                      | `CONVERSION_RULES`                        |
| `DECLARED_TYPEVAR_EXPORTED`                | `REMOVAL_RULES`                           |
| `IMPORTED_ELSEWHERE_IN_PROJECT`            | `REMOVAL_RULES`                           |
| `ORIGIN_IMPORTS_CONSTRUCTOR_CONDITIONALLY` | `LOCALIZATION_RULES`                      |
| `SHARES_FUNCTION_WITH_UNCONVERTIBLE`       | `ConvertTypeParameters`                   |
| `USED_IN_GENERIC_CLASS`                    | `ConvertTypeParameters`                   |
| `NAME_NOT_AT_MODULE_LEVEL`                 | `plan_localizations`                      |
| `NEW_NAME_NOT_FREE`                        | `PrivateTypeParameterCheck`               |
| `USE_NOT_RENAMEABLE`                       | `PrivateTypeParameterCheck`               |
| `READ_BY_DECORATOR_OR_DEFAULT`             | `PrivateTypeParameterCheck`               |

In a rules tuple, the first rule that refuses decides the reason. Commenting out an entry switches its rule off, after
which the recipe can write code that fails or breaks the files that import the name.

### Conversion

- The CLI rejects `--py` below `MIN_SUPPORTED_PYTHON = (3, 12)`; the recipe itself does not check it.
  `conversion_refusal` compares `min_python` with `PEP_696_MINIMUM = (3, 13)` for a `default=`.
- `type_param_text` carries over the bound or constraints of a `TypeVar` and `default=`, and drops every other
  argument. Variance is dropped because a function's type parameter has no variance; converting classes would have to
  refuse it. pyright and mypy report `bound=` on a `ParamSpec` or `TypeVarTuple`, an unknown keyword and a
  `TypeVar(name, **mapping)` as errors and ignore them.
- A legacy type parameter belongs to the function whose signature uses it. `signature_function` finds the functions
  whose parameter or return annotations use the name, and `owning_function` gives each use to the outermost of them.
  A use outside every such signature, such as `y: list[T] = []` in a function whose signature does not use `T`, goes
  to no function.
- Functions inside a class with the name in a base (`generic_classes`) are skipped.
- A function using a declaration that `conversion_refusal` rejects gets none of its type parameters, since PEP 695
  forbids mixing them with legacy ones. All refusals are therefore collected (`_plan_conversions`) before any
  parameter is added.
- `_add_type_params` replaces only the function's name (`f` → `f[T]`) or its existing bracket, never the body. All type
  parameters of a function go into one `replace()`, in declaration order with the defaulted ones last
  (`type_params_bracket`), since two edits on one node conflict. `type_param_text` writes each parameter (`T: int`,
  `**P`, `*Ts`, `= default`) from the declaration's own text.

### Removal

A declaration with no uses left (`uses_of` is empty) is orphaned and removed, unless `REMOVAL_RULES` refuses.
Conversion skips orphaned names too.

### Localisation

- The origin is parsed with `libcst.parse_module`, and its declaration is copied as written, with the comment trailing
  it when it is alone on its line (`declaration_text`). All names localised from one import statement are handled
  together.
- `NAME_NOT_AT_MODULE_LEVEL` is returned when the origin binds a name the arguments use (`declaration_argument_names`)
  only inside a block, or this file binds it to something else (`from_import_sources`).
- A name the origin imports, such as the constructor, is imported here from the same module, with its alias
  (`from_import_binding`). A lazy import of a name the arguments use stays lazy; the constructor is always imported
  eagerly. `rebase_relative_module` re-anchors a relative import of the origin on this file. A name the origin defines
  itself, or one whose module this file cannot name, is imported from the origin.
- The import a localisation replaces is this file's binding, so `is_safe_to_remove` checks it too. Only
  `DECLARED_TYPEVAR_EXPORTED` can refuse there, since the planner gets no `project_wide_imported_names`.
- An import whose names are now declared locally is narrowed, keeping its comments, or dropped with its trailing
  comment. The needed imports, once each, and then the declarations go after the last import that stays, so no import
  ends up below code (E402). If every import is dropped, they replace the last dropped import line (`_anchor_index`).
  They go where the replaced import was when it is dropped from a line with other statements, or when a statement
  between it and the last import reads one of its names. Merging, sorting and removing unused imports is left to the
  CLI's `ruff-imports` rule.

### Processing order

The CLI reads the imports of every file, excluded files included, into a `ProjectImportGraph`. It processes origins
before the files importing from them (`processing_order`); the files of an import cycle form one group. After each file,
the graph reads its imports again, and a file is processed again (`_merge_reports`) while the names the project imports
from it change. A name fixed the first time stays fixed in the report. A re-export through `pkg/__init__.py` is
localised there first, so its importers copy it from that file.

In one file, `SelfType` runs between `cross_file` and `converted`. Earlier, it would not convert a method that uses an
imported `TypeVar`; later, the report would list that `TypeVar` as converted to PEP 695.

Parsing with libcst takes most of the time, so the file is parsed once. Each of the three libcst recipes takes the
`root` of the one before as its `tree`; a commit writes the file and parses it again, so that tree is always
current. `SelfType` uses the RST backend, so after it changed the file `ConvertTypeParameters` parses it again.
`TypeParameterCheck` passes the trees on the same way.

`TypeCheckingToLazy` runs once per file after this loop (`_make_imports_lazy`), so the type parameter phases see the
imports as the project wrote them. Files that errored and excluded files are skipped.

### Private type parameters

`PrivateTypeParameterCheck` uses the RST backend. `DECLARATIONS` holds the patterns of a `def` with and without a
return annotation and of a `class`, each with `[$$tps]`; they are matched with `contained=True`, so the
definitions nested in a match are found too. The name of a type parameter is its first child, and its uses come from
`referenced_by`, so a module-level `_T` of the same name is left alone. `_renames` refuses all private type parameters
of a definition when a new name is not a valid identifier, would appear twice in its brackets, or is used
(`_names_used`, which also parses strings and reads `global` and `nonlocal`) or bound (`bound_names`) in the definition.
That comparison ignores leading underscores, because `__T` and `_T` of nested definitions would both become `T`. It also
refuses them when a decorator or parameter default reads an old name (`_names_read_outside_the_type_parameters`), when a
use is a string that cannot be rewritten (`_can_rename_in`), or when a string holds an old name but is not in
`referenced_by` (`_has_unresolved_string`), such as a string in a bound, a base class or a `type` statement. The
decorator and default check is needed because libcst's `ScopeProvider` places them in the type parameters' scope, so
`referenced_by` lists their reads of the old name as uses. `run` collects the renames by offset before it replaces
anything, because one string can hold the type parameters of a method and of its class; `_renamed_string` renames the
names inside such a string by their position.

### Lazy imports

`TypeCheckingToLazy` uses the RST backend. `TYPE_CHECKING_BLOCKS` holds `if TYPE_CHECKING:`,
`if typing.TYPE_CHECKING:` and `if False:` with a `$$includes` body, matched against the module's statements without
recursion. A pattern without `else` does not match an `if` with one. A pattern cannot restrict the statements a `$$`
placeholder captures, so `_can_be_lazy` matches each captured statement against `IMPORTS` and `FROM_IMPORTS`. It
rejects a statement that matches `STAR_IMPORT`, or whose `$module` is `__future__`: a pattern
`from __future__ import $$names` cannot be parsed, since Python checks the names of a `__future__` import. A block
is rewritten when all its statements are accepted
(`_can_be_lazy_block`) and none of them imports a name that is already bound. `_names_bound_before` takes those names
from the `builtins` module and from a `symtable` of the module's statements before the block.
`replace` puts the captured statements in place of the `if`, with `include_comments=False` so the comment above it
stays, and with `_make_lazy` as the transform of `$$includes`.

### Self type

`SelfType` uses the RST backend. `METHODS` holds the patterns of a method, a class method and `__new__` whose first
parameter's annotation `$t` is also the return type. `[$$type_parameters]` matches zero or more type parameters, so one
pattern covers both syntaxes. A pattern without decorators does not match a decorated function, so a static method and a
method with another decorator are not matched. `TYPE_VARIABLE` matches the module-level declarations. `_can_be_self`
checks the bound against the bases of the class with `class_base_arguments`, and the type parameter or declaration and
the uses of the name with `ast`. `_metaclasses` collects the metaclasses of the module, and `_is_bound_around` checks
whether a class or function around the method binds the name (`bound_names`). `_value_arguments` finds the arguments of `Literal` and
`Annotated` that are not types. `_self_imports` and `_guarded_self_imports` find the imports of `Self` at module level
and inside `TYPE_CHECKING_BLOCKS`, which the recipe shares with `TypeCheckingToLazy`, and `_binds_another_self` refuses
the module when another statement binds `Self`. `import_edits` adds the missing imports: `add_type_checking_import`
finds an existing block with a pattern and inserts after its last statement, so that the comments in the block stay.
`_convert` replaces the first parameter by its name, the `type_params` node with its brackets by the remaining type
parameters, and each use of the name in the other annotations (`_annotation_uses`) by `Self`.

## Related features

- [Typing modernisation](../../user/features/typing-modernisation.md)
- [PEP 695 type parameters](../../user/features/pep-695-type-parameters.md)
- [Private type parameters](../../user/features/private-type-parameters.md)
- [TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md)
- [Self type](../../user/features/self-type.md)

## Related concepts

- [Type parameters](../../user/concepts/type-parameters.md)
- [Rewrite semantics](../../user/concepts/rewrite-semantics.md)
- [Python version gates](../../user/features/typing-modernisation.md#feature-typing-modernisation-version-gates)

## Validated by test modules

See *Verified by test modules* in [Typing modernisation](../../user/features/typing-modernisation.md),
[PEP 695 type parameters](../../user/features/pep-695-type-parameters.md),
[Private type parameters](../../user/features/private-type-parameters.md),
[TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md) and
[Self type](../../user/features/self-type.md).

## Extension points

- A new recipe is a `PythonRefactoring` subclass in a module named after the class in `snake_case`, in
  `src/renaissance/recipes/`. `cli.py refactor` finds it by name. A CST recipe subclasses
  `PythonRefactoring[PythonCstNode]`.
- A new declaring constructor: add it to `_CONSTRUCTORS` and write its syntax in `type_param_text`, both in
  `type_parameter_declarations.py`.
- A keyword added by a later Python, or future PEP 695 syntax for variance or a bound on `**P`/`*Ts`: carry it over
  in `type_param_text`. Until then it is dropped.
- A new refusal rule: add an `UnsafeReason` member, a check function, a `RefusalRule` entry in the stage's tuple and
  an `UnsafeRule` message in `UNSAFE_RULES`, all in `type_parameter_rules.py`, a section on the recipe's feature page,
  and a row in *Constraints* of [Typing modernisation](../../user/features/typing-modernisation.md).
- A new version gate compares `min_python` with a constant holding the minimum Python from the syntax's own PEP, as
  `PEP_696_MINIMUM` and `PEP_810_MINIMUM` do.
- A namespace package ([PEP 420](https://peps.python.org/pep-0420/)) as an import's origin: extend
  `resolve_project_module`.

## Non-goals

The feature pages show what each case does to the user's code, mostly under *Known limitations*.

- Every file is parsed and analysed, with no caching. An origin is parsed once per importing statement, and a file is
  processed again while the names imported from it change.
- The target's minimum Python is not read from `requires-python`; `--py` sets `min_python`.
- Renamed imports (`from shapes import T as U`), lazy imports and imports inside blocks are not localised
  (`_Planner.run` reads only eager top-level `from` imports).
- A file importing with `from origin import *` is not an importer: `imported_project_names` records `"*"`, so the
  origin's declaration is removed once the origin itself no longer uses it.
- Only declarations in the file can block a function. A legacy type parameter that stays imported, such as
  `typing.AnyStr`, does not, so the function mixes both syntaxes.
- `__all__.extend(...)` and `__all__.append(...)` are not read by `_is_exported`.
- Only `__all__` marks a declaration as public. One that nothing in the project uses is removed, even if other
  projects import it; `--exclude` keeps such a file.
- A name used only in the string value of a `TypeAlias` is not a use for `uses_of`, so its declaration is removed.
- `Unpack[Ts]` → `*Ts` is left to `ruff`'s `UP044`, see [Rejected recipes](rejected-recipes.md).
- A statement on the same line as a removed declaration or a replaced import (`T = TypeVar("T"); x = 1`) is written
  back wrongly, a syntax error. `ruff`'s `E702` flags such lines.
- Without the `ruff-imports` rule (`--ignore ruff-imports`, or the recipe used as a library), the added imports are
  not merged or sorted.
- A decorator or a parameter default that reads `T` is evaluated outside the new type parameter's scope, but libcst
  places it inside, so the declaration looks unused and is removed.
- Declarations that break the naming rule of [PEP 484](https://peps.python.org/pep-0484/) (`T = U = TypeVar("T")`,
  `V = TypeVar("W")`, `TypeVar(name)`) are not handled. `ruff`'s `PLC0132` flags a mismatched name.
- A constructor from `from typing import *` is not imported with the copy (`ctor_source is None`).
- A `default=` that names another declaration is carried over as is, so `def f[U = T]` can still mean the module-level
  `T`.
- `type_param_text` does not look inside a `**mapping`. A `bound` in it is dropped, which pydantic, beartype and
  typeguard enforce at runtime, although type checkers do not.
- A constructor written with its module (`typing.TypeVar`) is not recognised by `_is_type_param_call`.
- Absolute imports are resolved from `<path>`, so in a `src/` layout run on the repository root, `from pkg.shapes import
  T` does not find `src/pkg/shapes.py`.

## Need to fix

Temporary list of defects the code should fix, with their issue where one exists. Each entry moves out once it is
fixed or accepted as a non-goal.

- The comment lines above a localised declaration are not copied, because the rewriter handles a comment as one line
  ([issue 189](https://github.com/TNO/Renaissance.Py/issues/189)).
- An existing type parameter bracket on a converted function is rebuilt on one line, losing its comments and line
  breaks (`_add_type_params`, [issue 279](https://github.com/TNO/Renaissance.Py/issues/279)).
- A localised declaration whose constructor this file already imports from another module adds a second import that
  shadows the first ([issue 279](https://github.com/TNO/Renaissance.Py/issues/279)).
- A file that starts with a UTF-8 byte order mark is corrupted: `def identity(x: T) -> T:` becomes
  `def ideidentity[T] T) -> T:` ([issue 153](https://github.com/TNO/Renaissance.Py/issues/153)).
- The ruff rules run in the CLI's working directory and hide their output (`ruff_utils.py`). A project without a
  `ruff` configuration gets the one of that directory, and a missing or failing `ruff` gives no message.
- `_report_generic_class_leftovers` adds `USED_IN_GENERIC_CLASS` to a name that was converted in a standalone function,
  so the message "only used inside a class that is generic over it" is wrong there.
- Type parameters of a `type` statement (`type A[_T] = list[_T]`) are neither renamed nor reported.
- `T = U = TypeVar("T")` leaves `U` undefined, and `V = TypeVar("W")` writes `def f[W](x: V) -> V`, both without a
  warning.
- The report writes "1 files" and "1 errors", and the reasons table counts names where the commit message counts
  files.
