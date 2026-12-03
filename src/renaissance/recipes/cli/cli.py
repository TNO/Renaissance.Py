# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Command-line entry point for running Python refactoring recipes on source files."""

import sys
from pathlib import Path

from renaissance.core.model import ASTShower
from renaissance.parser_bindings.project import PythonScanner
from renaissance.parser_bindings.python.ast import PythonRstNode
from renaissance.recipes.python_extractor import PythonExtractor
from renaissance.recipes.python_refactoring import PythonRefactoring


def refactor() -> None:
    """AI: Run the `refactor`/`extract`/`inspect` CLI subcommands based on `sys.argv`."""
    # TODO(pjljvandelaar): Move the lookup of a recipe by name from PythonRefactoring.process to here.
    #  The base class now imports its subclasses with importlib, which Import Linter does not see.
    #  The lookup only finds a recipe whose package is renaissance.recipes.<snake_case(name)> and exports the class.
    #  The docstring of process says it returns the subclass, but it runs the recipe.
    #  https://github.com/TNO/Renaissance.Py/issues/187
    # TODO(pjljvandelaar): Check that the class found is a subclass of PythonRefactoring: now any exported callable
    #  of a recipe package is called with the file.
    #  https://github.com/TNO/Renaissance.Py/issues/187
    # TODO(pjljvandelaar): Print a usage message for a missing argument, an unknown subcommand or an unknown recipe,
    #  instead of an IndexError, nothing, or a ModuleNotFoundError.
    #  https://github.com/TNO/Renaissance.Py/issues/187
    # TODO(pjljvandelaar): Add unit tests; then remove the cli exemptions of the test mirrors in pyproject.toml,
    #  and allow test.unit.recipes.cli in the recipes-cli-api contract.
    #  https://github.com/TNO/Renaissance.Py/issues/187

    if sys.argv[1] == "refactor":
        refactoring = sys.argv[2]
        files = [sys.argv[3]] if len(sys.argv) > 3 else PythonScanner().find_sources()
        print(f"Refactor {Path().cwd()}")
        for file in files:
            PythonRefactoring.process(refactoring, file)

    if sys.argv[1] == "extract":
        print(f"Extracting {Path().cwd()}")
        extractor = PythonExtractor()
        for file in PythonScanner().find_sources():
            filename = sys.argv[2]
            extractor.process(Path(file))
        extractor.save_graph(filename)

    if sys.argv[1] == "inspect":
        print(f"inspect {Path().cwd()}")
        file = sys.argv[2]
        ASTShower.focus = f"|{sys.argv[3]}"
        atu = PythonRstNode.load(Path(file))
        ASTShower.show_node(atu)


if __name__ == "__main__":
    refactor()
