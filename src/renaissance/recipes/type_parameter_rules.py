# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The reasons a typing recipe leaves code unchanged."""

from enum import StrEnum


class UnsafeReason(StrEnum):
    """Why a recipe leaves a type parameter, its declaration or an import unchanged."""

    NEW_NAME_NOT_FREE = "new_name_not_free"
    """The new name is already used in the definition, or is not a valid name."""

    USE_NOT_RENAMEABLE = "use_not_renameable"
    """The old name is in a string that cannot be changed safely."""

    READ_BY_DECORATOR_OR_DEFAULT = "read_by_decorator_or_default"
    """A decorator or parameter default reads another variable with the old name."""

    FILE_HAS_BYTE_ORDER_MARK = "file_has_byte_order_mark"
    """The file starts with a byte order mark, which makes an edit change the wrong text."""

    CONSTRUCTOR_NOT_FROM_TYPING = "constructor_not_from_typing"
    """`TypeVar` is not certainly the one from `typing` or `typing_extensions`."""

    ARGUMENT_RUNS_CODE = "argument_runs_code"
    """An argument has an effect, as in `TypeVar("T", bound=register())`."""

    EXPORTED_WITH_ALL = "exported_with_all"
    """`__all__` exports the name, so another project can import it."""

    MAYBE_USED_IN_STRING = "maybe_used_in_string"
    """A string has the name, as in `"list[T]"`, and can be a type that uses it."""

    OTHER_CODE_ON_SAME_LINE = "other_code_on_same_line"
    """A semicolon separates the declaration from another statement."""

    NO_PROJECT_GIVEN = "no_project_given"
    """The recipe has no project, so it cannot look for uses in other files."""

    MAYBE_USED_IN_OTHER_FILE = "maybe_used_in_other_file"
    """Another file of the project can use the name, for example by importing it."""

    BLOCK_HAS_ELSE = "block_has_else"
    """The `if TYPE_CHECKING:` block has an `else` or `elif`, which runs instead of the import."""

    OTHER_CODE_IN_BLOCK = "other_code_in_block"
    """The `if TYPE_CHECKING:` block has a statement that is not an import."""

    IMPORT_NEVER_LAZY = "import_never_lazy"
    """The block has a star import or a `__future__` import, which cannot be lazy."""

    NAME_ALREADY_BOUND = "name_already_bound"
    """The block imports a name that a builtin or an earlier statement has, so a lazy import would replace its value."""
