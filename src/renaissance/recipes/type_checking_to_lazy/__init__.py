# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The recipe that turns module-level `if TYPE_CHECKING:` import blocks into PEP 810 lazy imports."""

from renaissance.recipes.type_checking_to_lazy.type_checking_to_lazy import TypeCheckingToLazy

__all__ = [
    "TypeCheckingToLazy",
]
