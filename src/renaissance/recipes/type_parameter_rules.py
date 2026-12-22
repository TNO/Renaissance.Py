# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The reasons a recipe leaves a type parameter unchanged."""

from enum import StrEnum


class UnsafeReason(StrEnum):
    """Why a recipe leaves a type parameter or its declaration unchanged."""

    NEW_NAME_NOT_FREE = "new_name_not_free"
    USE_NOT_RENAMEABLE = "use_not_renameable"
    READ_BY_DECORATOR_OR_DEFAULT = "read_by_decorator_or_default"
    NAMED_IN_STRING = "named_in_string"
    PROJECT_UNKNOWN = "project_unknown"
    IMPORTED_ELSEWHERE_IN_PROJECT = "imported_elsewhere_in_project"
    SHARES_ITS_LINE = "shares_its_line"
