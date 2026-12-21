<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Guidelines for AI agents

These guidelines apply to every AI agent that contributes to or reviews Renaissance.Py.

Renaissance.Py is a Python framework for analysing and transforming source code. It finds code with syntax patterns,
filters the matches, and rewrites the source text. It supports Python, C, C++ and Java through several parsers.

The project documentation in `docs/` also applies, in particular `docs/glossary.md`,
`docs/developer/coding-conventions.md`, `docs/developer/architecture/code-architecture.md`, and, for tests,
`docs/developer/architecture/adr/08_pytest_suite.md`.

## Tool-specific files

This is the only instruction file for AI agents. Any other file for an AI tool contains only its settings and a
reference to this file, and follows `docs/developer/tool-configuration.md`.

## Contributing

### General

- Keep a pull request to one feature or fix.
- Write code, comments, documentation and review comments in British English (en-GB).
- Fix the cause instead of adding a workaround or suppressing a check.
- Change code, tests, documentation and tools together, so that the pull request is complete.
- Before proposing a change, run the checks of the CI workflows in `.github/workflows/`, and make them pass.
  Do not add code that the lint budget rejects; see `docs/developer/coding-conventions.md`.

### Python code

- The project targets Python 3.15 only. Do not add compatibility code for older versions. `lazy` imports and
  `frozendict` are valid.
- Distinguish node identity (the same parser node, possibly in different wrappers) from structural equality
  (equivalent code, possibly at another position), also in `in`, `.index` and `.remove`. `is` is not reliable for
  every parser: tree-sitter creates new wrappers.
- Analyses and transformations treat AST nodes as read-only and immutable, so that they work with every parser.
  A parser may provide mutable nodes.
- Transformations change the text, not the tree.
- Distinguish byte offsets from character offsets, so that non-ASCII source works.
- A rewrite keeps the encoding of the file, and the comments and layout outside the code it replaces.
- Reuse an existing function, dependency or ruff rule instead of duplicating it.
- A module parses with `ast` or with libcst, not with both.
- Use a plain `for` loop for side effects, not a comprehension.
- Prefer a `lazy` import to an `if TYPE_CHECKING:` block.
- A docstring covers the parameters, return value, side effects, exceptions and constraints that a caller needs to
  know, and does not repeat the signature. A comment explains why, not what.

### Core

The core, `src/renaissance/{syntax_tree,common,utils}/`, is independent of language and parser. Knowledge of one
language or parser belongs in `src/renaissance/integrations/`.

### Recipes

A recipe, in `src/renaissance/recipes/`, rewrites source code that its author has never seen.

- Handle valid input that could be broken by the rewrite: nested scopes, shadowed names, names that other files
  import, decorators, string annotations and comments.
- When a rewrite is not certainly safe, leave the code unchanged.
- Find and replace code with patterns, and take bindings, scopes and usages from the Python integration
  (`referenced_by`, `references`). Do not import libcst.
- Do not add a recipe that repeats what a ruff rule already fixes; see `docs/developer/modules/rejected-recipes.md`.

### Tests

Tests are in `test/` and `features/`.

- Choose the PyHamcrest matcher that names the check (`instance_of`, `same_instance`, `has_item`) instead of
  comparing a Boolean expression with `True` or `False`.
- Use `@pytest.mark.parametrize` for cases that differ only in their data.
- A test must be able to fail, and asserts the intended behaviour rather than the current output.
  A test that exposes a known bug is a strict `xfail`, not a weaker assertion.
- Do not test third-party packages, and do not duplicate tests.

### Documentation

Documentation is in `docs/`.

- The documentation describes the intended behaviour. When the code deviates from it, report the deviation instead
  of documenting the limitation.
- Do not refer to issues or pull requests in the documentation: their text can change, and a number does not tell a
  reader what it is about. Describe the content instead.
- List the tests and code files of a changed feature in `docs/developer/feature-test-map/core.md`. Add a new page to
  the index of its section and to the `nav` of `mkdocs.yml`, and follow the template for its type in
  `docs/documentation-system/templates/`.
- Use the terms of the glossary, and only names, options, paths and examples that exist in the code.
- Keep pages short: one idea per sentence, no repetition between pages, no implementation history.
- Document only what is specific to this project. Do not explain third-party tools and libraries, such as uv, LLVM
  or an editor: link to their documentation, and state only what this project needs, such as a version or the folder
  to run a command from.
- Numbered lists use `1.` for every item.

## Reviewing

Be concise and technical. Explain the concrete problem first, then the fix. Put correctness, typing and
maintainability before style.

### Scope

- Only comment on what the pull request changes. Do not request refactorings or fixes unrelated to it. An open issue
  is a proposal, not a rule.
- CI already runs the checks in `.github/workflows/`. Do not repeat what they report.
- Report a problem only with a concrete input or state that triggers it.
- Do not ask to convert existing bare `assert` statements to PyHamcrest.

### Checks

1. Completeness: code, tests, documentation and tools change together. Behaviour, names or command-line options that
   change are also changed in the pages that describe them, and a changed feature is in the feature-test map.
1. Location: each change is in the right place in the repository. Report a general function that is added next to
   the change that needs it, keeping the change small at the cost of the repository structure, when it belongs in a
   shared module. Report knowledge of one language or parser in the core, also when no import gives it away. Report
   a new tool-specific file that does not follow `docs/developer/tool-configuration.md`.
1. Duplication: new code or text does not repeat an existing function, dependency, ruff rule, test or documentation
   page.
1. Interaction: report untested interaction with other features, for example a recipe combined with other recipes,
   or a change to the core and the parsers that use it.
1. Minimal and concise documentation: the text is short, and describes only what is specific to this project, not
   third-party tools and libraries.
1. Correctness and design: the rules under [Contributing](#contributing) are followed. A docstring matches what the
   code does, not only exists. Report private code that nothing uses, or that only its own tests use; unused public
   API is not dead code, because users of the framework call it.
1. Focus: report a pull request that combines unrelated features or fixes.

### AGENTS.md

`docs/developer/agents.md` includes this file from another folder, so relative links in it would break. Check that
file paths in `AGENTS.md` are plain code text, such as `docs/glossary.md`, rather than links. Links to headings in the
file itself and absolute URLs work.
