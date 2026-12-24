# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The reasons a typing recipe leaves code unchanged."""

from enum import StrEnum


class UnsafeReason(StrEnum):
    """Why a recipe leaves a type parameter, its declaration, a method or an import unchanged."""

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

    ARGUMENT_NOT_SUPPORTED = "argument_not_supported"
    """A type parameter cannot have an argument of the declaration, as in `ParamSpec("P", bound=int)`."""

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

    DEFAULT_NEEDS_NEWER_PYTHON = "default_needs_newer_python"
    """The declaration has a `default`, and a type parameter can only have one from Python 3.13."""

    SELF_ALREADY_BOUND = "self_already_bound"
    """The file uses the name `Self` for something else than the one from `typing`."""

    TYPE_VARIABLE_BOUND_TWICE = "type_variable_bound_twice"
    """The name of the `TypeVar` is assigned more than once, so it is not certain what it means."""

    BELONGS_TO_OUTER_SCOPE = "belongs_to_outer_scope"
    """The `TypeVar` is a type parameter of a function or class around the class, as in `def make[T]()`."""

    CLASS_IS_METACLASS = "class_is_metaclass"
    """The method is in a metaclass, where `Self` is not allowed."""

    CLASS_IS_GENERIC = "class_is_generic"
    """The class of the method is generic over the `TypeVar`, as in `class Box[T]` or `class Box(Generic[T])`."""

    HAS_CONSTRAINTS_OR_DEFAULT = "has_constraints_or_default"
    """The `TypeVar` has constraints, a default or another option, which `Self` cannot have."""

    BOUND_NOT_THE_CLASS = "bound_not_the_class"
    """The bound of the `TypeVar` is not the class of the method or one of its bases."""

    USED_BY_OTHER_TYPE_PARAMETER = "used_by_other_type_parameter"
    """Another type parameter of the method uses the `TypeVar`, as in `[T, U: list[T]]`."""

    USES_OTHER_TYPE_VARIABLE = "uses_other_type_variable"
    """The function also needs a type variable that cannot be converted, such as `AnyStr`, and it cannot mix both kinds."""

    NAME_HAS_OTHER_MEANING = "name_has_other_meaning"
    """The bound, constraints or default have a name that means something else at the function."""

    USED_IN_BODY = "used_in_body"
    """The body of the method or function uses the `TypeVar` itself, and not only as a type."""

    USED_AS_VALUE = "used_as_value"
    """An annotation uses the name as a value and not as a type, as in `Literal["T"]`."""

    NAME_ALREADY_BOUND = "name_already_bound"
    """The block imports a name that a builtin or an earlier statement has, so a lazy import would replace its value."""
