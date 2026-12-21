<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Tool configuration

To keep the repository free of files for each tool, such as linters, type checkers, editors and AI agents:

1. Configure a tool in its section of `pyproject.toml`, when it supports one.
1. Otherwise, put its file in the tool's own directory, such as `.github/`, `.vscode/` or `.claude/`.
1. Use the root of the repository only when the tool supports no other location, such as `.editorconfig`,
   `.gitattributes` or `.coderabbit.yml`.

A configuration file holds only the tool's settings.
Rules and guidance belong in the documentation, and for AI agents in [`AGENTS.md`](../agents.md).
