<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Documentation conventions

These conventions apply to the documentation in `docs/`, and to the README and the other Markdown files in the repository.
The [documentation policies](../../documentation-system/policies/index.md) add rules for links, images and the glossary.

## Content

- The documentation describes the intended behaviour.
  When the code deviates from it, report the deviation instead of documenting the limitation.
- Use the terms of the [glossary](../../glossary.md), and only names, options, paths and examples that exist in the code.
- Document only what is specific to this project.
  Do not explain third-party tools and libraries, such as uv, LLVM or an editor: link to their documentation,
  and state only what this project needs, such as the folder to run a command from.
- State a decision and its reason, not its current value.
  Write "the project supports a single Python version, the one in `requires-python` in `pyproject.toml`,
  because backward compatibility increases the development and maintenance effort", not "the project supports Python 3.15".
  When a volatile value is unavoidable, refer to its single source, or give a command that prints it, instead of copying it.
- Do not refer to issues or pull requests of Renaissance.Py.
  An issue is either a requirement that is not yet addressed, and then belongs in the issue tracker, or it is incorporated,
  and then the documentation describes the result itself, without the issue;
  see the [general conventions](index.md#general) on keeping code and documentation in sync.
- Do refer to the issue of a third-party tool or package when Renaissance.Py depends on its bug,
  for example through a workaround or a disabled check.
  Link the issue and describe it briefly, so that the dependency is removed once the bug is fixed.

## Style

- Keep pages short: one idea per sentence, no repetition between pages, no implementation history.
- Numbered lists use `1.` for every item.

## Structure

- Follow the [template](../../documentation-system/templates/index.md) for the type of a new page.
- Add a new page to the index of its section and to the `nav` of `mkdocs.yml`.
- List the tests and code files of a changed feature in the [feature-test map](../feature-test-map/core.md).
