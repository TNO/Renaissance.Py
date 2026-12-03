# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The rejuvenate command, which runs the refactoring recipes and the extractors from the command line."""

from renaissance.recipes.cli.cli import refactor

__all__ = [
    "refactor",
]
