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

Recipes are `PythonRefactoring` subclasses that rewrite one Python file at a time, for gaps `ruff` does not fully or safely cover.
This page covers `TypeParameterCheck`, the recipe behind
[Type parameter modernization](../../user/features/type-parameter-modernization.md), `PrivateTypeParameterCheck`, the recipe behind
[Private type parameters](../../user/features/private-type-parameters.md), `TypeCheckingToLazy`, the recipe behind
[TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md), `SelfType`, the recipe behind
[Self type](../../user/features/self-type.md), and `RemoveOrphanedTypeParameters`, the recipe behind
[Unused type parameter declarations](../../user/features/unused-type-parameter-declarations.md).
The feature pages describe what they change and refuse; this page says where it is decided.

## Location

- `src/renaissance/recipes/type_parameter_check.py`: the `TypeParameterCheck` pipeline and the edits its phases write.
- `src/renaissance/recipes/type_parameter_rules.py`: the reasons a type parameter is left unconverted, and the refusal rules.
- `src/renaissance/recipes/type_parameter_declarations.py`: reads and rewrites a declaration (`T = TypeVar(...)`).
- `src/renaissance/recipes/type_parameter_localization.py`: decides which imported type parameters get a local declaration,
  and the imports and text that replace them.
- `src/renaissance/recipes/type_parameter_uses.py`: finds where a declared name is used.
- `src/renaissance/recipes/private_type_parameter_check.py`: `PrivateTypeParameterCheck`,
  which drops the leading underscore from the type parameters of functions and classes and from every use they bind.
- `src/renaissance/recipes/type_checking_to_lazy.py`: `TypeCheckingToLazy`,
  which replaces module-level `if TYPE_CHECKING:` import blocks by lazy imports.
- `src/renaissance/recipes/self_type.py`: `SelfType`, which replaces a `TypeVar` that annotates `self` or `cls` by `Self`.
- `src/renaissance/recipes/remove_orphaned_type_parameters.py`: `RemoveOrphanedTypeParameters`,
  which removes the module-level declarations of type parameters that nothing in the project uses.
- `src/renaissance/project/python_project.py`: `PythonProject`, the Python files under a root directory.
  `uses_elsewhere` tells whether another file can use a name from a file.
- `src/renaissance/recipes/import_edits.py`: `add_future_annotations` and `add_type_checking_import`,
  which add an import to the module of any recipe on the RST backend.
- `src/renaissance/recipes/step_runner.py`: `Step`/`run_steps`, runs fix actions in order and commits only the ones that fixed something.
- `src/renaissance/recipes/python_refactoring.py`: the base class.
  `typed_root` gives the root node as the recipe's node class.
  `outcomes` holds what the last `run()` decided about each subject.
- `src/renaissance/recipes/outcome.py`: `Outcome`, one decision of a recipe: its subject, whether it changed, and why not.
- `src/renaissance/utils/import_resolution.py`: the import statements of a module and what they bind,
  the resolution of `from X import Y` to a project file, the re-anchoring of a relative import on another file, and `ProjectImportGraph`,
  the names each project file imports from the others.
- `src/renaissance/integrations/python/ast/util.py`: `bound_names`, the names an `ast` node binds,
  shared by `PrivateTypeParameterCheck` and `SelfType`.
- `src/renaissance/utils/cst_utils.py`: a module's top-level statements,
  the names they read or bind and the comment trailing a statement's line.
- `src/renaissance/utils/ruff_utils.py`: `run_ruff_import_cleanup` (`ruff check --fix --select F401,I001`) and `run_ruff_format`
  (`ruff format`), which the CLI runs on the changed files.
- `src/rejuvenation/migration_type_recipes.py`: the CLI.
  It sets the recipe attributes, orders and repeats the files with `ProjectImportGraph`, runs the `ruff` step and writes the report.

## Public entry points

<!-- rumdl-disable MD013 -->
<!-- RECHECK when rumdl is updated: MD013 reflow moves list-item content after a table from 4 to 2 spaces, out of the list, see https://github.com/rvben/rumdl/issues/1126 -->

- `TypeParameterCheck.check()` (and `run()`) runs the three phases through `run_steps`, committing to disk between
  them. Each phase returns `{name: "fixed" | "unsafe"}` and records the `UnsafeReason` of each unsafe name:

    | Phase                            | Step label   | Reasons attribute           |
    | -------------------------------- | ------------ | --------------------------- |
    | `localize_imported_typevars()`   | `cross_file` | `cross_file_unsafe_reasons` |
    | `convert_declared_typevars()`    | `converted`  | `converted_unsafe_reasons`  |
    | `remove_orphaned_declarations()` | `orphaned`   | `orphaned_unsafe_reasons`   |

    `converted_unsafe_reasons` can also hold a fixed name that a generic class still uses (`USED_IN_GENERIC_CLASS`).

- `type_param_kinds` maps each type parameter name the phases see to `"TypeVar"`, `"ParamSpec"` or `"TypeVarTuple"`.

- The CLI sets these attributes before `check()`:

    | Attribute                     | Value                                                                       |
    | ----------------------------- | --------------------------------------------------------------------------- |
    | `min_python`                  | `--py`                                                                      |
    | `project_root`                | `<path>`, or the file's folder for a single file                            |
    | `project_wide_imported_names` | `ProjectImportGraph.imported_names` of the file                             |
    | `ignore_localize_origins`     | the absolute paths of the `--ignore` files                                  |
    | `localize_imports`            | `False` with `--no-localization`                                            |

    `ignored_names` then holds the names this file imports from those files, or from any project file when
    `localize_imports` is `False`.

- `PythonRefactoring.process("TypeParameterCheck", file)`, used by `cli.py refactor`, sets none of these attributes.
  `min_python` stays `MIN_SUPPORTED_PYTHON`, so a `default=` is refused, and `project_wide_imported_names` stays empty,
  so a declaration that other files import is removed.

- `PrivateTypeParameterCheck.run()` renames every private type parameter it can and commits. Each private type
  parameter of each definition is an `Outcome` with its kind, and with an `UnsafeReason` when it keeps its underscore.
  It is run with `cli.py refactor`.

- `TypeCheckingToLazy.run()` rewrites every eligible block and commits. `lazy_imports` then holds the number of import
  statements in those blocks. It is run with `cli.py refactor`.

- `SelfType.run()` rewrites every eligible method and commits. Each converted method is a changed `Outcome`, named
  `Class.method`. It is run with `cli.py refactor`.

<!-- rumdl-enable MD013 -->

- `RemoveOrphanedTypeParameters.run()` removes every unused declaration where that is safe and commits.
  Each unused declaration is an `Outcome` with its kind, and with an `UnsafeReason` when it stays.
  The caller sets `project` to a `PythonProject` first; without it, every declaration stays.

## Internal structure

### Common

- `TypeParameterCheck` uses the CST backend (`PythonRefactoring[PythonCstNode]`) and reads the tree through `typed_root`.
  Each edit replaces only the node it changes, so formatting and comments elsewhere are kept.
- `uses_of` takes a declaration's uses from libcst's scope analysis (`referenced_by`).
  A use inside a string annotation or `cast("T", x)` counts.
  A `T` that a PEP 695 type parameter of an enclosing function or class declares does not.
- Files are read with universal newlines, and a modified file is written back with LF, also on the lines the recipe did not change.
  A file the recipe does not modify is not rewritten.

### Refusals

`is_safe_to_remove`, `is_safe_to_localize` and `conversion_refusal` return an `UnsafeReason` or `None`.
Each reason has a message in `UNSAFE_RULES`, which the report prints; the report links `DOCS_BASE_URL` once.

| Reason                                     | Decided by                                      |
| ------------------------------------------ | ----------------------------------------------- |
| `NO_PEP695_EQUIVALENT`                     | `CONVERSION_RULES`                              |
| `PEP696_VERSION_GATE`                      | `CONVERSION_RULES`                              |
| `DECLARED_TYPEVAR_EXPORTED`                | `REMOVAL_RULES`                                 |
| `IMPORTED_ELSEWHERE_IN_PROJECT`            | `REMOVAL_RULES`, `RemoveOrphanedTypeParameters` |
| `ORIGIN_IMPORTS_CONSTRUCTOR_CONDITIONALLY` | `LOCALIZATION_RULES`                            |
| `SHARES_FUNCTION_WITH_UNCONVERTIBLE`       | `convert_declared_typevars`                     |
| `USED_IN_GENERIC_CLASS`                    | `convert_declared_typevars`                     |
| `NAME_NOT_AT_MODULE_LEVEL`                 | `plan_localizations`                            |
| `NEW_NAME_NOT_FREE`                        | `PrivateTypeParameterCheck`                     |
| `USE_NOT_RENAMEABLE`                       | `PrivateTypeParameterCheck`                     |
| `READ_BY_DECORATOR_OR_DEFAULT`             | `PrivateTypeParameterCheck`                     |
| `NAMED_IN_STRING`                          | `RemoveOrphanedTypeParameters`                  |
| `PROJECT_UNKNOWN`                          | `RemoveOrphanedTypeParameters`                  |
| `SHARES_ITS_LINE`                          | `RemoveOrphanedTypeParameters`                  |

In a rules tuple, the first rule that refuses decides the reason.
Commenting out an entry switches its rule off, after which the recipe can write code that fails or breaks the files that import the name.

### Conversion

- The CLI rejects `--py` below `MIN_SUPPORTED_PYTHON = (3, 12)`; the recipe itself does not check it.
  `conversion_refusal` compares `min_python` with `PEP_696_MINIMUM = (3, 13)` for a `default=`.
- A keyword outside `_CONVERTIBLE_KEYWORDS` is refused (`NO_PEP695_EQUIVALENT`) instead of dropped.
  `covariant` and `contravariant` (on `TypeVar` and `ParamSpec`) and `infer_variance` are dropped,
  because a function's type parameter has no variance.
  Converting classes would have to refuse them.
- A legacy type parameter belongs to the function whose signature uses it.
  `signature_function` finds the functions whose parameter or return annotations use the name,
  and `owning_function` gives each use to the outermost of them.
  A use outside every such signature, such as `y: list[T] = []` in a function whose signature does not use `T`, goes to no function.
- Functions inside a class with the name in a base (`generic_classes`) are skipped.
- A function using a declaration that `conversion_refusal` rejects gets none of its type parameters,
  since PEP 695 forbids mixing them with legacy ones.
  All refusals are therefore collected (`_plan_conversions`) before any parameter is added.
- `_add_type_params` replaces only the function's name (`f` → `f[T]`) or its existing bracket, never the body.
  All type parameters of a function go into one `replace()`, in declaration order with the defaulted ones last (`type_params_bracket`),
  since two edits on one node conflict.
  `type_param_text` writes each parameter (`T: int`, `**P`, `*Ts`, `= default`) from the declaration's own text.

### Removal

A declaration with no uses left (`uses_of` is empty) is orphaned and removed, unless `REMOVAL_RULES` refuses.
Conversion skips orphaned names too.

### Localization

- The origin is parsed with `libcst.parse_module`, and its declaration is copied as written,
  with the comment trailing it when it is alone on its line (`declaration_text`).
  All names localized from one import statement are handled together.
- `NAME_NOT_AT_MODULE_LEVEL` is returned when the origin binds a name the arguments use (`declaration_argument_names`) only inside a block,
  or this file binds it to something else (`from_import_sources`).
- A name the origin imports, such as the constructor, is imported here from the same module, with its alias (`from_import_binding`).
  `rebase_relative_module` re-anchors a relative import of the origin on this file.
  A name the origin defines itself, or one whose module this file cannot name, is imported from the origin.
- The import a localization replaces is this file's binding, so `is_safe_to_remove` checks it too.
  Only `DECLARED_TYPEVAR_EXPORTED` can refuse there, since the planner gets no `project_wide_imported_names`.
- An import whose names are now declared locally is narrowed, keeping its comments, or dropped with its trailing comment.
  The needed imports, once each, and then the declarations go after the last import that stays, so no import ends up below code (E402).
  If every import is dropped, they replace the last dropped import line (`_anchor_index`).
  They go where the replaced import was when it is dropped from a line with other statements,
  or when a statement between it and the last import reads one of its names.
  Merging, sorting and removing unused imports is left to the CLI's `ruff` step.

### Processing order

The CLI reads the imports of every file, `--ignore` files included, into a `ProjectImportGraph`.
It processes origins before the files importing from them (`processing_order`); the files of an import cycle form one group.
After each file, the graph reads its imports again,
and a file is processed again (`_merge_reports`) while the names the project imports from it change.
A re-export through `pkg/__init__.py` is localized there first, so its importers copy it from that file.

### Private type parameters

`PrivateTypeParameterCheck` uses the RST backend.
`DECLARATIONS` holds the patterns of a `def` with and without a return annotation and of a `class`, each with `[$$tps]`;
they are matched with `contained=True`, so the definitions nested in a match are found too.
The name of a type parameter is its first child, and its uses come from `referenced_by`,
so a module-level `_T` of the same name is left alone.
`_renames` refuses all private type parameters of a definition when a new name is not a valid identifier,
would appear twice in its brackets, or is used
(`_names_used`, which also parses strings and reads `global` and `nonlocal`) or bound (`bound_names`) in the definition.
That comparison ignores leading underscores, because `__T` and `_T` of nested definitions would both become `T`.
It also refuses them when a decorator or parameter default reads an old name (`_names_read_outside_the_type_parameters`),
when a use is a string that cannot be rewritten (`_can_rename_in`), or when a string holds an old name
but is not in `referenced_by` (`_has_unresolved_string`), such as a string in a bound, a base class or a `type` statement.
The decorator and default check is needed because libcst's `ScopeProvider` places them in the type parameters' scope,
so `referenced_by` lists their reads of the old name as uses.
`run` collects the renames by offset before it replaces anything,
because one string can hold the type parameters of a method and of its class;
`_renamed_string` renames the names inside such a string by their position.

### Lazy imports

`TypeCheckingToLazy` uses the RST backend.
`TYPE_CHECKING_BLOCKS` holds `if TYPE_CHECKING:`, `if typing.TYPE_CHECKING:` and `if False:` with a `$$includes` body,
matched against the module's statements without recursion.
A pattern without `else` does not match an `if` with one.
A pattern cannot restrict the statements a `$$` placeholder captures,
so `_can_be_lazy` matches each captured statement against `IMPORTS` and `FROM_IMPORTS`.
It rejects a statement that matches `STAR_IMPORT`, or whose `$module` is `__future__`:
a pattern `from __future__ import $$names` cannot be parsed, since Python checks the names of a `__future__` import.
A block is rewritten when all its statements are accepted (`_lazy_import_count`) and none of them imports a name that is already bound.
`_names_bound_before` takes those names from the `builtins` module and from a `symtable` of the module's statements before the block.
`replace` puts the captured statements in place of the `if`, with `include_comments=False` so the comment above it stays,
and with `_make_lazy` as the transform of `$$includes`.

### Self type

`SelfType` uses the RST backend.
`METHODS` holds the patterns of a method, a class method and `__new__` whose first parameter's annotation `$t` is also the return type.
`[$$type_parameters]` matches zero or more type parameters, so one pattern covers both syntaxes.
A pattern without decorators does not match a decorated function, so a static method and a method with another decorator are not matched.
`TYPE_VARIABLE` matches the module-level declarations.
`_can_be_self` checks the bound against the bases of the class with `class_base_arguments`,
and the type parameter or declaration and the uses of the name with `ast`.
`_metaclasses` collects the metaclasses of the module,
and `_is_bound_around` checks whether a class or function around the method binds the name (`bound_names`).
`_value_arguments` finds the arguments of `Literal` and `Annotated` that are not types.
`_self_imports` and `_guarded_self_imports` find the imports of `Self` at module level and inside `TYPE_CHECKING_BLOCKS`,
which the recipe shares with `TypeCheckingToLazy`, and `_binds_another_self` refuses the module when another statement binds `Self`.
`import_edits` adds the missing imports: `add_type_checking_import` finds an existing block with a pattern and inserts
after its last statement, so that the comments in the block stay.
`_convert` replaces the first parameter by its name, the `type_params` node with its brackets by the remaining type parameters,
and each use of the name in the other annotations (`_annotation_uses`) by `Self`.

### Unused declarations

`RemoveOrphanedTypeParameters` uses the CST backend.
Each kind in `KINDS` gives a pattern `$name = TypeVar($$args, **$$kws)`, which is matched against the module's statements without recursion.
A declaration is unused when `$name` has no `referenced_by`.
`_reason_to_keep` then decides whether it stays, and asks `PythonProject.uses_elsewhere` last.

`PythonProject` takes its files from `PythonScanner` once, but reads them again for each question, so it sees the changes a recipe made.
It skips a file whose text has neither the name nor an `import *`.
In the others it looks for the patterns `from $module import $$names` and `$object.<name>`.
It does not resolve `$module` to a file, but compares its last part with the name of the file or package.
This keeps too much when two modules have the same name, but it needs no import roots, so a `src/` directory makes no difference.
A file that libcst cannot parse counts as a use.
For the exceptions it raises then, `PythonProject` imports libcst; the recipe does not.

## Related features

- [Type parameter modernization](../../user/features/type-parameter-modernization.md)
- [Private type parameters](../../user/features/private-type-parameters.md)
- [TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md)
- [Self type](../../user/features/self-type.md)
- [Unused type parameter declarations](../../user/features/unused-type-parameter-declarations.md)

## Related concepts

- [Type parameters](../../user/concepts/type-parameters.md)
- [Rewrite semantics](../../user/concepts/rewrite-semantics.md)
- [Python version gates](../../user/features/type-parameter-modernization.md#feature-type-parameter-modernization-version-gates)

## Validated by test modules

See *Verified by test modules* in [Type parameter modernization](../../user/features/type-parameter-modernization.md),
[Private type parameters](../../user/features/private-type-parameters.md),
[TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md),
[Self type](../../user/features/self-type.md)
and [Unused type parameter declarations](../../user/features/unused-type-parameter-declarations.md).

## Extension points

- A new recipe is a `PythonRefactoring` subclass in a module named after the class in `snake_case`, in `src/renaissance/recipes/`.
  `cli.py refactor` finds it by name.
  A CST recipe subclasses `PythonRefactoring[PythonCstNode]` and reads the tree through `typed_root`.
- A new declaring constructor: add it to `_CONSTRUCTORS` and `_CONVERTIBLE_KEYWORDS`, and write its syntax in `type_param_text`,
  all in `type_parameter_declarations.py`.
- A keyword added by a later Python, or future PEP 695 syntax for variance or a bound on `**P`/`*Ts`:
  add it to `_CONVERTIBLE_KEYWORDS` and carry it over in `type_param_text`.
- A new refusal rule: add an `UnsafeReason` member, a check function,
  a `RefusalRule` entry in the stage's tuple and an `UnsafeRule` message in `UNSAFE_RULES`, all in `type_parameter_rules.py`,
  and a section on the feature page.
- A new version gate compares `min_python` with a constant holding the minimum Python from the syntax's own PEP, as `PEP_696_MINIMUM` does.
- A namespace package ([PEP 420](https://peps.python.org/pep-0420/)) as an import's origin: extend `resolve_project_module`.
- `Step`/`run_steps` is generic and can be reused by any recipe.

## Non-goals

The feature page shows what each case does to the user's code, mostly under *Known limitations*.

- Every file is parsed and analysed, with no caching.
  An origin is parsed once per importing statement, and a file is processed again while the names imported from it change.
- The target's minimum Python is not read from `requires-python`; `--py` sets `min_python`.
- Renamed imports (`from shapes import T as U`) and imports inside blocks are not localized
  (`_Planner.run` reads only top-level `from` imports).
- A file importing with `from origin import *` is not an importer: `imported_project_names` records `"*"`,
  so the origin's declaration is removed once the origin itself no longer uses it.
- Only declarations in the file can block a function.
  A legacy type parameter that stays imported, such as `typing.AnyStr`, does not, so the function mixes both syntaxes.
- `__all__.extend(...)` and `__all__.append(...)` are not read by `_is_exported`.
- Only `__all__` marks a declaration as public.
  One that nothing in the project uses is removed, even if other projects import it; `--ignore` keeps such a file.
- A name used only in the string value of a `TypeAlias` is not a use for `uses_of`, so its declaration is removed.
- `Unpack[Ts]` → `*Ts` is left to `ruff`'s `UP044`, see [Rejected recipes](rejected-recipes.md).
- A statement on the same line as a removed declaration or a replaced import
  (`T = TypeVar("T"); x = 1`) is written back wrongly, a syntax error.
  `ruff`'s `E702` flags such lines.
- Without the `ruff` step (`--no-ruff`, or the recipe used as a library), the added imports are not merged or sorted.
- A decorator or a parameter default that reads `T` is evaluated outside the new type parameter's scope, but libcst places it inside,
  so the declaration looks unused and is removed.
- Declarations that break the naming rule of [PEP 484](https://peps.python.org/pep-0484/)
  (`T = U = TypeVar("T")`, `V = TypeVar("W")`, `TypeVar(name)`) are not handled.
  `ruff`'s `PLC0132` flags a mismatched name.
- A constructor from `from typing import *` is not imported with the copy (`ctor_source is None`).
- A `default=` that names another declaration is carried over as is, so `def f[U = T]` can still mean the module-level `T`.
- A constructor written with its module (`typing.TypeVar`) is not recognised by `_is_type_param_call`.
- Absolute imports are resolved from `<path>`, so in a `src/` layout run on the repository root,
  `from pkg.shapes import T` does not find `src/pkg/shapes.py`.

## Need to fix

Temporary list of defects the code should fix, with their issue where one exists.
Each entry moves out once it is fixed or accepted as a non-goal.

- The comment lines above a localized declaration are not copied, because the rewriter handles a comment as one line
  ([issue 189](https://github.com/TNO/Renaissance.Py/issues/189)).
- An existing type parameter bracket on a converted function is rebuilt on one line, losing its comments and line breaks
  (`_add_type_params`, [issue 279](https://github.com/TNO/Renaissance.Py/issues/279)).
- A localized declaration whose constructor this file already imports from another module adds a second import that shadows the first
  ([issue 279](https://github.com/TNO/Renaissance.Py/issues/279)).
- A file that starts with a UTF-8 byte order mark is corrupted: `def identity(x: T) -> T:` becomes `def ideidentity[T] T) -> T:`
  ([issue 153](https://github.com/TNO/Renaissance.Py/issues/153)).
- The `ruff` step runs in the CLI's working directory and hides its output (`ruff_utils.py`).
  A project without a `ruff` configuration gets the one of that directory, and a missing or failing `ruff` gives no message.
- `_report_generic_class_leftovers` adds `USED_IN_GENERIC_CLASS` to a name that was converted in a standalone function,
  so the message "only used inside a class that is generic over it" is wrong there.
- Type parameters of a `type` statement (`type A[_T] = list[_T]`) are neither renamed nor reported.
- `T = U = TypeVar("T")` leaves `U` undefined, and `V = TypeVar("W")` writes `def f[W](x: V) -> V`, both without a warning.
- The report writes "1 files" and "1 errors", and the reasons table counts names where the commit message counts files.
