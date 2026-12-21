<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Development conventions

These conventions apply to every developer, human or AI agent, who contributes to or reviews Renaissance.Py.
[`AGENTS.md`](../agents.md) refers AI agents to these pages and adds only what is specific to agents.

## General

- Keep a pull request to one feature or fix.
- Make a pull request complete: change code, tests, documentation and tools together. Behaviour, names and
  command-line options that change are also changed in the pages that describe them.
- Put each change where it belongs in the repository. A general function belongs in a shared module, not next to the
  one change that needs it, even when that keeps the change smaller.
- Fix the cause instead of adding a workaround or suppressing a check.
- Reuse an existing function, dependency, test or page instead of duplicating it.
- Write code, comments, documentation and reviews in British English (en-GB).
- Make the checks of the CI workflows in `.github/workflows/` pass.

## Pages

1. [Coding conventions](coding-conventions.md)
1. [Test conventions](test-conventions.md)
1. [Documentation conventions](documentation-conventions.md)
1. [Tool configuration](tool-configuration.md)
