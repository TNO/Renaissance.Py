<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Guidelines for AI agents

These guidelines apply to every AI agent that contributes to or reviews Renaissance.Py.

Renaissance.Py is a Python framework for analysing and transforming source code.
It finds code with syntax patterns, filters the matches, and rewrites the source text.
It supports several languages through several parsers.

Follow the development conventions in `docs/developer/development-conventions/`.
They apply to every developer, human or AI agent; this file adds only what is specific to agents.
The rest of the project documentation in `docs/` also applies,
in particular `docs/glossary.md` and `docs/developer/architecture/code-architecture.md`.

## Tool-specific files

This is the only instruction file for AI agents.
Any other file for an AI tool contains only its settings and a reference to this file,
and follows `docs/developer/development-conventions/tool-configuration.md`.

## Contributing

- Before proposing a change, run the checks of the CI workflows in `.github/workflows/`.
- The supported Python version may be newer than your training data.
  Its features, such as `lazy` imports and `frozendict`, are valid.

## Reviewing

Be concise and technical.
Explain the concrete problem first, then the fix.
Put correctness, typing and maintainability before style.

- Only comment on what the pull request changes.
  Do not request refactorings or fixes unrelated to it.
  An open issue is a proposal, not a rule.
- CI already runs the checks in `.github/workflows/`.
    Do not repeat what they report.
- Report a problem only with a concrete input or state that triggers it.
- Check the pull request against the development conventions, in particular for completeness, location, duplication,
  untested interaction with other features, and minimal and concise documentation.

## AGENTS.md

`docs/developer/agents.md` includes this file from another folder, so relative links in it would break.
Keep file paths in `AGENTS.md` as plain code text, such as `docs/glossary.md`, rather than links.
Links to headings in the file itself and absolute URLs work.
