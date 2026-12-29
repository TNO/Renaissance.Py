<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Typing recipes

{ #codemod-typing-recipes }

**Stable ID:** `CODEMOD-TYPING-RECIPES`

## Responsibility

The typing recipes are `PythonRefactoring` subclasses that modernise the types in one Python file at a time,
for gaps `ruff` does not fully or safely cover:

- `PrivateTypeParameterCheck`: [Private type parameters](../../user/features/private-type-parameters.md)
- `TypeCheckingToLazy`: [TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md)
- `SelfType`: [Self type](../../user/features/self-type.md)
- `ConvertTypeParameters`: [Convert type parameters](../../user/features/convert-type-parameters.md)
- `RemoveOrphanedTypeParameters`: [Orphaned type parameters](../../user/features/orphaned-type-parameters.md)

`migration_type_recipes.py` runs them all on a project: [Typing modernisation](../../user/features/typing-modernisation.md).

The feature pages describe what they change and refuse; this page says where it is decided.

## Location

- `src/renaissance/recipes/type_parameter_rules.py`: `UnsafeReason`, the reasons a recipe leaves a type parameter, its declaration,
  a method or an import unchanged.
- `src/renaissance/recipes/private_type_parameter_check.py`: `PrivateTypeParameterCheck`,
  which drops the leading underscore from the type parameters of functions and classes and from every use they bind.
- `src/renaissance/recipes/type_checking_to_lazy.py`: `TypeCheckingToLazy`,
  which replaces module-level `if TYPE_CHECKING:` import blocks by lazy imports.
- `src/renaissance/recipes/self_type.py`: `SelfType`, which replaces a `TypeVar` that annotates `self` or `cls` by `Self`.
- `src/renaissance/recipes/convert_type_parameters.py`: `ConvertTypeParameters`,
  which gives the functions that use a module-level type variable type parameters of their own.
- `src/renaissance/recipes/type_variable_declarations.py`: `reason_to_keep_declaration`,
  the check of a declaration that `ConvertTypeParameters` and `RemoveOrphanedTypeParameters` share, and `imports_from_typing`,
  which tells whether a definition imports a name from `typing`.
- `src/renaissance/recipes/remove_orphaned_type_parameters.py`: `RemoveOrphanedTypeParameters`,
  which removes the module-level declarations of type parameters that nothing in the project uses.
- `src/renaissance/project/python_project.py`: `PythonProject`, the Python files under a root directory.
  `uses_elsewhere` tells whether another file can use a name from a file.
- `src/renaissance/recipes/import_edits.py`: `add_future_annotations` and `add_type_checking_import`,
  which add an import to the module of any recipe on the CST backend, and `imports_name`,
  which tells whether a statement imports a name from a module.
  `top_of_module` returns the statements that E402 of `ruff` allows above an import, and `add_imports_at_top` adds imports there.
- `src/renaissance/recipes/python_refactoring.py`: the base class.
  `body` holds the top-level statements of the module.
  `outcomes` holds what the last `run()` decided about each subject, and `record` adds one.
  `has_byte_order_mark` tells whether the file starts with a UTF-8 byte order mark, which makes an edit unsafe on the CST backend.
  `captured` returns the nodes that placeholders capture in a match, and `comment_after` the comment on the last line of a simple statement.
- `src/renaissance/recipes/outcome.py`: `Outcome`, one decision of a recipe: its subject, whether it changed, and why not.
- `src/renaissance/integrations/python/ast/cst_names.py`: `variables`, the names in a `PythonCstNode` that stand for a variable,
  `expression_in_string`, the expression that a string such as an annotation holds, `names_used`, the names in both, and `names_bound`,
  the names that module-level statements bind.
- `src/renaissance/utils/ruff_utils.py`: `RuffCleanup`, which removes the unused imports of the files a recipe changed (`F401`),
  sorts their imports (`I001`) and formats them, but only where `ruff` had nothing to report before the change.
- `src/rejuvenation/migration_type_recipes.py`: the command that runs the recipes on a project, with `Migration`,
    which runs the chosen `Rule`s.
- `src/rejuvenation/migration_report.py`: `MigrationReport`, what a migration did, as a commit message and as Markdown, and `RuleResult`,
  the outcomes of one rule.

## Public entry points

- `PrivateTypeParameterCheck.run()` renames every private type parameter it can and commits.
  Each private type parameter of each definition is an `Outcome` with its kind, and with an `UnsafeReason` when it keeps its underscore.
  It is run with `cli.py refactor`.

- `TypeCheckingToLazy.run()` rewrites every eligible block and commits.
  Each import statement directly in a module-level block is an `Outcome`, and has an `UnsafeReason` when its block stays.
  It is run with `cli.py refactor`.

- `SelfType.run()` rewrites every eligible method and commits.
  Each method with a `TypeVar` as the type of `self` or `cls` and as return type is an `Outcome`, named `Class.method`,
  and has an `UnsafeReason` when it stays.
  It is run with `cli.py refactor`.

- `ConvertTypeParameters.run()` converts every eligible function and commits.
  Each outermost function with a module-level type variable in its signature is an `Outcome`, and has an `UnsafeReason` when it stays.
  It is run with `cli.py refactor`.

- `RemoveOrphanedTypeParameters.run()` removes every orphaned declaration where that is safe and commits.
  Each orphaned declaration is an `Outcome` with its kind, and with an `UnsafeReason` when it stays.
  The caller sets `project` to a `PythonProject` first; without it, every declaration stays.

- `Migration(files, root, min_python, rules).run()` runs the chosen rules on the files and returns a `MigrationReport`.
  `main` in the same module is its command line.

## Internal structure

### Common

- Files are read with universal newlines, and a modified file is written back with LF, also on the lines the recipe did not change.
  A file the recipe does not modify is not rewritten.

### Refusals

Each recipe records an `UnsafeReason` in the `Outcome` of each type parameter, function,
method or import that it looks at but leaves unchanged.
`SelfType` looks at the methods that match one of the patterns in `METHODS` and whose annotation refers to a `TypeVar` of the file.

| Reason                         | Recorded by                                             |
| ------------------------------ | ------------------------------------------------------- |
| `NEW_NAME_NOT_FREE`            | `PrivateTypeParameterCheck`                             |
| `USE_NOT_RENAMEABLE`           | `PrivateTypeParameterCheck`, `SelfType`                 |
| `READ_BY_DECORATOR_OR_DEFAULT` | `PrivateTypeParameterCheck`, `ConvertTypeParameters`    |
| `FILE_HAS_BYTE_ORDER_MARK`     | All                                                     |
| `CONSTRUCTOR_NOT_FROM_TYPING`  | `RemoveOrphanedTypeParameters`, `ConvertTypeParameters` |
| `ARGUMENT_RUNS_CODE`           | `RemoveOrphanedTypeParameters`, `ConvertTypeParameters` |
| `ARGUMENT_NOT_SUPPORTED`       | `ConvertTypeParameters`                                 |
| `EXPORTED_WITH_ALL`            | `RemoveOrphanedTypeParameters`                          |
| `MAYBE_USED_IN_STRING`         | `RemoveOrphanedTypeParameters`                          |
| `OTHER_CODE_ON_SAME_LINE`      | `RemoveOrphanedTypeParameters`                          |
| `NO_PROJECT_GIVEN`             | `RemoveOrphanedTypeParameters`                          |
| `MAYBE_USED_IN_OTHER_FILE`     | `RemoveOrphanedTypeParameters`                          |
| `BLOCK_HAS_ELSE`               | `TypeCheckingToLazy`                                    |
| `OTHER_CODE_IN_BLOCK`          | `TypeCheckingToLazy`                                    |
| `IMPORT_NEVER_LAZY`            | `TypeCheckingToLazy`                                    |
| `NAME_ALREADY_BOUND`           | `TypeCheckingToLazy`                                    |
| `DEFAULT_NEEDS_NEWER_PYTHON`   | `ConvertTypeParameters`                                 |
| `SELF_ALREADY_BOUND`           | `SelfType`                                              |
| `TYPE_VARIABLE_BOUND_TWICE`    | `SelfType`, `ConvertTypeParameters`                     |
| `BELONGS_TO_OUTER_SCOPE`       | `SelfType`                                              |
| `CLASS_IS_METACLASS`           | `SelfType`                                              |
| `CLASS_IS_GENERIC`             | `SelfType`, `ConvertTypeParameters`                     |
| `HAS_CONSTRAINTS_OR_DEFAULT`   | `SelfType`                                              |
| `BOUND_NOT_THE_CLASS`          | `SelfType`                                              |
| `USED_BY_OTHER_TYPE_PARAMETER` | `SelfType`                                              |
| `USES_OTHER_TYPE_VARIABLE`     | `ConvertTypeParameters`                                 |
| `NAME_HAS_OTHER_MEANING`       | `ConvertTypeParameters`                                 |
| `USED_IN_BODY`                 | `SelfType`, `ConvertTypeParameters`                     |
| `USED_AS_VALUE`                | `SelfType`                                              |

### Private type parameters

`PrivateTypeParameterCheck` uses the CST backend.
`DECLARATIONS` holds the patterns of a `def` with and without a return annotation and of a `class`, each with `[$$tps]`;
they are matched with `contained=True`, so the definitions nested in a match are found too.
The uses of a type parameter come from `referenced_by`, so a module-level `_T` of the same name is left alone.
`_reason_to_keep` refuses all private type parameters of a definition when a new name is not a valid identifier,
would appear twice in its brackets, or is one of the `names_used` in the definition: its variables and those in its strings.
That comparison ignores leading underscores, because `__T` and `_T` of nested definitions would both become `T`.
It also refuses them when a decorator or parameter default reads an old name, which it checks in the captures `EVALUATED_OUTSIDE`,
when a use is a string that cannot be rewritten (`_can_rename_in`),
or when a string holds an old name but is not in `referenced_by` (`_has_unresolved_string`), such as a string in a bound,
a base class or a `type` statement.
The decorator and default check is needed because libcst's `ScopeProvider` places them in the type parameters' scope,
so `referenced_by` lists their reads of the old name as uses.
`run` collects the renames by offset before it replaces anything,
because one string can hold the type parameters of a method and of its class;
`_renamed_string` renames the variables in the expression of such a string.

### Lazy imports

`TypeCheckingToLazy` uses the CST backend.
`TYPE_CHECKING_BLOCKS` holds `if TYPE_CHECKING:`, `if typing.TYPE_CHECKING:` and `if False:` with a `$$includes` body.
`run` adds `else: $$others` to each of them and matches it against the module's statements without recursion.
That pattern also matches a block without `else`, and `$$others` is then empty.
A pattern cannot restrict the statements a `$$` placeholder captures, so `_reason_to_keep` matches each captured statement itself:
it has to match `IMPORT`, which matches every import statement, and none of `NEVER_LAZY_IMPORTS`.
A block also stays when it imports a name that is already bound.
`_names_bound_before` takes those names from the `builtins` module and from the module's statements before the block.
`names_bound` reads the names that statements bind from their `symtable`.
`replace` puts the captured statements in place of the `if`, with `include_comments=False` so the comment above it stays,
and with `_make_lazy` as the transform of `$$includes`.
For a block below `top_of_module`, `_take_out` removes the block instead and returns its lazy imports with their comments.
`add_imports_at_top` then adds those of all such blocks in one edit.

### Self type

`SelfType` uses the CST backend.
`CLASS` matches every class, also a nested one.
`METHODS` holds the patterns of a method, a class method and `__new__` whose first parameter's annotation `$t` is also the return type;
they are matched against the statements directly in the class.
`[$$type_parameters]` matches zero or more type parameters, so one pattern covers both syntaxes.
A pattern without decorators does not match a decorated function, so a static method and a method with another decorator are not matched.
`references` tells which `TypeVar` the annotation `$t` means: a type parameter, or a declaration that matches `TYPE_VARIABLE`.
A method without one is skipped.
`_reason_to_keep_module` refuses every method of a file where another statement binds `Self`,
which `_binds_another_self` reads from `symtable`.
`_reason_to_keep` checks the other rules for one method, mostly with `names_used` on the parts that the patterns capture.
`_reason_to_keep_bound` accepts a declaration that matches `PLAIN_TYPE_VARIABLES`, and compares the bound with the class and its bases.
`VALUES` holds the patterns of the arguments of `Literal` and `Annotated` that are not types.
`_metaclasses` collects the metaclasses of the module.
`_self_imports` and `_guarded_self_imports` find the imports of `Self` at module level and inside `TYPE_CHECKING_BLOCKS`,
which the recipe shares with `TypeCheckingToLazy`.
`import_edits` adds the missing imports: `add_type_checking_import` finds an existing block with a pattern and inserts
after its last statement, so that the comments in the block stay.
`_convert` replaces the first parameter by its name, the type parameters with their brackets by the remaining ones,
and each use of the name in the other annotations (`_uses`) by `Self`.

### Convert type parameters

`ConvertTypeParameters` uses the CST backend.
`DECLARATION` is matched against the module's statements without recursion, and `$constructor` has to be one of `PREFIXES`.
`run` first collects the type parameters of each function, because it can write the brackets of a function only once.
`_type_parameters` finds the functions with `referenced_by`: those with a use in an annotation of their signature,
except when a function around them has one too.
A use in a base of a class makes that class generic, so its methods do not get the type parameter.
`_keyword` reads one argument with a pattern, such as `bound=$value`.
`_reason_to_keep_declaration` and `_reason_to_keep_values` check what holds for every function,
and `_reason_to_keep` what depends on the function.
`_is_read_inside` finds the uses in the body that need the declared object; `_is_typing_cast` recognises the calls that do not.
For `NAME_HAS_OTHER_MEANING`, `_names_bound_around` reads the names that the code around a function binds from `symtable`.
It counts every scope in the module-level statement around the function, so it can refuse too much.

### Orphaned type parameters

`RemoveOrphanedTypeParameters` uses the CST backend.
The pattern `$name = $constructor($$args, **$$kws)` is matched against the module's statements without recursion.
A match is a declaration when `$constructor` is one of `KINDS`, and it is orphaned when `$name` has no `referenced_by`.
`reason_to_keep_declaration` then decides whether the call can go:
every definition in the `references` of `$constructor` must be an import from `typing` or `typing_extensions`,
and no argument may have an effect.
`_reason_to_keep_name` decides whether the name can go, and asks `PythonProject.uses_elsewhere` last.
`run` repeats `_remove_unused` until it removes nothing, because the new code can have other orphaned declarations.

`PythonProject` finds its files with `PythonScanner` for each question, and skips a file whose text has neither the name nor an `import *`.
It parses each of the others once, and again when its content changes.
`_Uses` holds what it then keeps of a file: the matches of `from $module import $$names`, the attributes, and the strings with a dot.
When the file calls `getattr`, the values of its strings count too, except in a declaration such as `T = TypeVar("T")`.
A name that a dict maps to a module of the project, as in `{"T": "pkg.shapes"}`, only counts for that module.
The module must be written with a dot, because a single word can also be a label.
It does not resolve `$module` to a file, but compares its last part with the name of the file or package.
This keeps too much when two modules have the same name, but it needs no import roots, so a `src/` directory makes no difference.
A file that libcst cannot parse counts as a use.
For the exceptions it raises then, `PythonProject` imports libcst; the recipe does not.

### Migration

`_STEPS` holds the rules that run a recipe, in their order, each with a `summary` for the commit message.
`Migration.run` runs each step on all files before the next one starts,
because `RemoveOrphanedTypeParameters` has to see what `ConvertTypeParameters` left in the other files.
Parsing takes most of the time, so `_run_step` skips a file whose text does not match the `subject` of the step.
A `subject` has to match every file in which the recipe can find something.
`_run_step` catches every exception, writes the content from before the recipe back, and keeps the error for the report.
One `PythonProject` serves all steps, so each file is searched for uses only once per change.
`RuffCleanup` is created before the first step, because it records which files are clean.
It also stops the command there when `ruff` rejects the settings of the project.
When `ruff` fails after the recipes, for example because it cannot write a file, the report has its error.

## Related features

- [Typing modernisation](../../user/features/typing-modernisation.md)
- [Private type parameters](../../user/features/private-type-parameters.md)
- [TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md)
- [Self type](../../user/features/self-type.md)
- [Convert type parameters](../../user/features/convert-type-parameters.md)
- [Orphaned type parameters](../../user/features/orphaned-type-parameters.md)

## Related concepts

- [Type parameters](../../user/concepts/type-parameters.md)
- [Rewrite semantics](../../user/concepts/rewrite-semantics.md)

## Validated by test modules

See *Verified by test modules* in [Private type parameters](../../user/features/private-type-parameters.md),
[TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md), [Self type](../../user/features/self-type.md),
[Convert type parameters](../../user/features/convert-type-parameters.md),
[Orphaned type parameters](../../user/features/orphaned-type-parameters.md)
and [Typing modernisation](../../user/features/typing-modernisation.md).

## Extension points

- A new recipe is a `PythonRefactoring` subclass in a module named after the class in `snake_case`, in `src/renaissance/recipes/`.
  `cli.py refactor` finds it by name.
  A CST recipe subclasses `PythonRefactoring[PythonCstNode]` and passes the same class to `super().__init__`.
- A new recipe in the migration: add a `Rule` and a `_Step`, and a row in the table of rules on the feature page.
- A new refusal: add an `UnsafeReason` member, the check in the recipe, a row in the table of *Refusals* and a section on the feature page.
- A new kind of declaration for `RemoveOrphanedTypeParameters`: add its constructor to `KINDS`,
  and the module it comes from to `CONSTRUCTOR_IMPORTS` in `type_variable_declarations.py`.

## Non-goals

The feature pages show what each case does to the user's code, mostly under *Known limitations*.

- `Unpack[Ts]` → `*Ts` is left to `ruff`'s `UP044`, see [Rejected recipes](rejected-recipes.md).
- Removing imports that a recipe leaves unused is left to `ruff`'s `F401`.
