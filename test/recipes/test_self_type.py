# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the SelfType recipe.

Pyright, set to Python 3.12, compares the code before and after the recipe, and the interpreter evaluates the annotations
of the converted code.
"""

import annotationlib
import inspect
import json
import runpy
from pathlib import Path
from typing import NamedTuple

import pyright
import pytest
from hamcrest import assert_that, equal_to, has_item, has_key, has_property, not_, only_contains
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.self_type import SelfType
from renaissance.recipes.type_parameter_rules import UnsafeReason

PYRIGHT_CONFIG = '{"typeCheckingMode": "standard", "pythonVersion": "3.12"}\n'

SELF_IMPORTED = "from typing import Self, TypeVar\n"
ANNOTATED_IMPORTED = "from typing import Annotated, Self, TypeVar\n"
SELF_NOT_IMPORTED = "from typing import TypeVar\n"
SELF_TYPE_CHECKING = "from typing import TYPE_CHECKING, TypeVar\n\nif TYPE_CHECKING:\n    from typing import Self\n"
SELF_TYPE_CHECKING_FUTURE = f"from __future__ import annotations\n\n{SELF_TYPE_CHECKING}"
SELF_ADDED = "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from typing import Self\n"
TRY_IMPORT = "try:\n    from typing import TypeVar\nexcept ImportError:\n    from typing_extensions import TypeVar\n"

COPY = "    def copy(self: T) -> T:\n        return self\n"
COPY_CONVERTED = "    def copy(self) -> Self:\n        return self\n"
COPY_GENERIC = "    def copy[T](self: T) -> T:\n        return self\n"
MERGE = "    def merge(self: T, other: T) -> T:\n        return self\n"
MERGE_CONVERTED = "    def merge(self, other: Self) -> Self:\n        return self\n"


def _module(method: str, imports: str = SELF_IMPORTED, typevar: str = 'T = TypeVar("T", bound="Shape")') -> str:
    """Return a module with imports, the declaration typevar, and a class Shape that holds method."""
    return f"{imports}\n{typevar}\n\n\nclass Shape:\n{method}"


def _generic_module(method: str, imports: str = "from typing import Self\n") -> str:
    """Return a module with imports and a class Shape that holds method, without a TypeVar declaration."""
    return f"{imports}\n\nclass Shape:\n{method}"


SAFETY_SOURCES = [
    pytest.param(
        _module(
            "    def __new__(cls: type[T]) -> T:\n        return object.__new__(cls)\n\n"
            f"{COPY}\n{MERGE}\n"
            '    def tag(self: T, label: str = "T") -> T:\n        return self\n\n'
            "    @classmethod\n    def make(cls: type[T]) -> T:\n        return cls()\n",
            "from typing import Self, TypeVar, reveal_type\n",
        )
        + "\n\nclass Circle(Shape):\n    pass\n\n\n"
        "reveal_type(Circle())\nreveal_type(Circle().copy())\nreveal_type(Circle().merge(Circle()))\nreveal_type(Circle.make())\n"
        "Circle().merge(Shape())\n",
        id="self-imported",
    ),
    pytest.param(
        _module(MERGE, SELF_TYPE_CHECKING.replace("TypeVar", "TypeVar, reveal_type"))
        + "\n\nclass Circle(Shape):\n    pass\n\n\nreveal_type(Circle().merge(Circle()))\nCircle().merge(Shape())\n",
        id="self-in-type-checking",
    ),
    pytest.param(
        _module("    def merge(self: T, other: T | None) -> T:\n        return self\n", "from typing import TypeVar, reveal_type\n")
        + "\n\nclass Circle(Shape):\n    pass\n\n\nreveal_type(Circle().merge(None))\nCircle().merge(Shape())\n",
        id="self-not-imported",
    ),
    pytest.param(
        _generic_module(
            f"{COPY_GENERIC}\n"
            "    def merge[T](self: T, other: T) -> T:\n        return self\n\n"
            "    def pair[T, U](self: T, other: U) -> T:\n        return self\n\n"
            "    @classmethod\n    def make[T: Shape](cls: type[T]) -> T:\n        return cls()\n",
            "from typing import Self, reveal_type\n",
        )
        + "\n\nclass Circle(Shape):\n    pass\n\n\n"
        "reveal_type(Circle().copy())\nreveal_type(Circle().merge(Circle()))\nreveal_type(Circle().pair(1))\n"
        "reveal_type(Circle.make())\nCircle().merge(Shape())\n",
        id="type-parameters",
    ),
    pytest.param(
        _module(
            f"{MERGE}\n    async def wait(self: T) -> T:\n        return self\n\n    def T(self: T) -> T:\n        return self\n",
            "from typing import Self, TypeVar, reveal_type\n",
        )
        + "\n\nclass Circle(Shape):\n    pass\n\n\nreveal_type(Circle().wait)\nreveal_type(Circle().T())\nCircle().merge(Shape())\n",
        id="async-and-method-with-the-name",
    ),
]


class _Diagnostic(NamedTuple):
    """One pyright finding, without its file and line: an added import moves the lines."""

    severity: str
    message: str


def _type_check(source: str, directory: Path) -> list[_Diagnostic]:
    """Return every diagnostic pyright reports for source, `reveal_type` results included."""
    (directory / "pyrightconfig.json").write_text(PYRIGHT_CONFIG)
    (directory / "shapes.py").write_text(source)
    result = pyright.run("--outputjson", "shapes.py", capture_output=True, text=True, cwd=directory)
    output = str(result.stdout)
    report = json.loads(output[output.index("{") :])
    return [_Diagnostic(item["severity"], item["message"]) for item in report["generalDiagnostics"]]


def _define_shape(source: str, directory: Path) -> type:
    """Run source as a module and return its class Shape."""
    file = directory / "shapes.py"
    file.write_text(source)
    shape = runpy.run_path(str(file))["Shape"]
    if not isinstance(shape, type):
        message = "the module defines no class Shape"
        raise TypeError(message)
    return shape


def _evaluated_annotations(cls: type) -> list[dict[str, object]]:
    """Return the annotations of each method of cls, evaluated as Python 3.12 to 3.13 do when it defines them."""
    functions = [getattr(value, "__func__", value) for value in vars(cls).values()]
    methods = [function for function in functions if inspect.isfunction(function)]
    return [annotationlib.get_annotations(method, format=annotationlib.Format.VALUE) for method in methods]


def run_in_memory(mocker: MockerFixture, source: str, min_python: tuple[int, int] = (3, 12)) -> SelfType:
    """Run SelfType in memory on source, for a project that supports min_python and later, and return the recipe."""
    mocker.patch(
        "renaissance.integrations.python.ast.factory.PythonFactory.create",
        return_value=PythonCstNode.load_from_text(source),
    )
    recipe = SelfType(Path("x.py"))
    recipe.in_memory = True
    recipe.min_python = min_python
    recipe.run()
    return recipe


def run_recipe(mocker: MockerFixture, source: str) -> str:
    """Run SelfType in memory on source and return the resulting code."""
    return run_in_memory(mocker, source).apply_to_string()


class TestSelfType:
    """Tests for SelfType.run."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(_module(COPY), _module(COPY_CONVERTED), id="self"),
            pytest.param(
                _module("    @classmethod\n    def make(cls: type[T]) -> T:\n        return cls()\n"),
                _module("    @classmethod\n    def make(cls) -> Self:\n        return cls()\n"),
                id="classmethod",
            ),
            pytest.param(
                _module("    def __new__(cls: type[T]) -> T:\n        return object.__new__(cls)\n"),
                _module("    def __new__(cls) -> Self:\n        return object.__new__(cls)\n"),
                id="new",
            ),
            pytest.param(
                _module('    def copy(self: "T") -> "T":\n        return self\n'),
                _module(COPY_CONVERTED),
                id="quoted",
            ),
            pytest.param(_module(MERGE), _module(MERGE_CONVERTED), id="other-parameter"),
            pytest.param(
                _module("    def extend(self: T, others: list[T]) -> T:\n        return self\n"),
                _module("    def extend(self, others: list[Self]) -> Self:\n        return self\n"),
                id="in-a-subscript",
            ),
            pytest.param(
                _module('    def scale(self: T, factor: float = 1.0, *, key: str = "") -> T:\n        return self\n'),
                _module('    def scale(self, factor: float = 1.0, *, key: str = "") -> Self:\n        return self\n'),
                id="default-values",
            ),
            pytest.param(
                _module('    def tag(self: T, label: str = "T") -> T:\n        return self\n'),
                _module('    def tag(self, label: str = "T") -> Self:\n        return self\n'),
                id="default-value-with-the-name",
            ),
            pytest.param(
                _module("    def scale(self: T, T: float) -> T:\n        return self\n"),
                _module("    def scale(self, T: float) -> Self:\n        return self\n"),
                id="parameter-with-the-name",
            ),
            pytest.param(
                _module("    def merge(self: T, *others: T, **named: T) -> T:\n        return self\n"),
                _module("    def merge(self, *others: Self, **named: Self) -> Self:\n        return self\n"),
                id="variadic-parameters",
            ),
            pytest.param(
                _module('    def scale(self: T, other: Annotated[T, "unit"]) -> T:\n        return self\n', ANNOTATED_IMPORTED),
                _module('    def scale(self, other: Annotated[Self, "unit"]) -> Self:\n        return self\n', ANNOTATED_IMPORTED),
                id="annotated-type",
            ),
            pytest.param(
                _module(COPY, typevar='T = TypeVar("T")'),
                _module(COPY_CONVERTED, typevar='T = TypeVar("T")'),
                id="no-bound",
            ),
            pytest.param(
                _module(MERGE, SELF_NOT_IMPORTED),
                _module(MERGE_CONVERTED, f"from __future__ import annotations\n\n{SELF_NOT_IMPORTED}{SELF_ADDED}"),
                id="self-not-imported",
            ),
            pytest.param(
                _module(MERGE, SELF_TYPE_CHECKING),
                _module(MERGE_CONVERTED, SELF_TYPE_CHECKING_FUTURE),
                id="self-in-type-checking",
            ),
            pytest.param(
                _module("    def merge(self: T, other: T | None) -> T:\n        return self\n", SELF_TYPE_CHECKING),
                _module("    def merge(self, other: Self | None) -> Self:\n        return self\n", SELF_TYPE_CHECKING_FUTURE),
                id="union-with-self-in-type-checking",
            ),
            pytest.param(
                _module(COPY, SELF_NOT_IMPORTED) + "\n\nfrom typing import Self\n",
                _module(COPY_CONVERTED, f"from __future__ import annotations\n\n{SELF_NOT_IMPORTED}") + "\n\nfrom typing import Self\n",
                id="self-imported-below-the-class",
            ),
            pytest.param(
                _module(MERGE, SELF_TYPE_CHECKING_FUTURE),
                _module(MERGE_CONVERTED, SELF_TYPE_CHECKING_FUTURE),
                id="self-in-type-checking-with-future-annotations",
            ),
            pytest.param(
                _module(COPY, TRY_IMPORT),
                f"from __future__ import annotations\n\n{SELF_ADDED}\n" + _module(COPY_CONVERTED, TRY_IMPORT),
                id="type-variable-imported-in-a-try",
            ),
            pytest.param(_generic_module(COPY_GENERIC), _generic_module(COPY_CONVERTED), id="type-parameter"),
            pytest.param(
                _generic_module("    @classmethod\n    def make[T](cls: type[T]) -> T:\n        return cls()\n"),
                _generic_module("    @classmethod\n    def make(cls) -> Self:\n        return cls()\n"),
                id="type-parameter-classmethod",
            ),
            pytest.param(
                _generic_module("    def __new__[T](cls: type[T]) -> T:\n        return object.__new__(cls)\n"),
                _generic_module("    def __new__(cls) -> Self:\n        return object.__new__(cls)\n"),
                id="type-parameter-new",
            ),
            pytest.param(
                _generic_module("    def copy[T: Shape](self: T) -> T:\n        return self\n"),
                _generic_module(COPY_CONVERTED),
                id="type-parameter-with-a-bound",
            ),
            pytest.param(
                _generic_module("    def pair[T, U](self: T, other: U) -> T:\n        return self\n"),
                _generic_module("    def pair[U](self, other: U) -> Self:\n        return self\n"),
                id="type-parameter-before-another",
            ),
            pytest.param(
                _generic_module("    def pair[U, T](self: T, other: U) -> T:\n        return self\n"),
                _generic_module("    def pair[U](self, other: U) -> Self:\n        return self\n"),
                id="type-parameter-after-another",
            ),
            pytest.param(
                _generic_module(
                    "    def merge[\n        T,\n    ](\n        self: T,\n        other: T,\n    ) -> T:\n        return self\n"
                ),
                _generic_module("    def merge(\n        self,\n        other: Self,\n    ) -> Self:\n        return self\n"),
                id="type-parameter-multi-line",
            ),
            pytest.param(
                _module("    async def copy(self: T) -> T:\n        return self\n"),
                _module("    async def copy(self) -> Self:\n        return self\n"),
                id="async",
            ),
            pytest.param(
                _module("    def T(self: T) -> T:\n        return self\n"),
                _module("    def T(self) -> Self:\n        return self\n"),
                id="method-with-the-name",
            ),
            pytest.param(
                _module('    def copy(self: T) -> T:\n        """Return a T."""\n        return self\n'),
                _module('    def copy(self) -> Self:\n        """Return a T."""\n        return self\n'),
                id="docstring-with-the-name",
            ),
            pytest.param(
                _module("    def merge(self: \uff34, other: T) -> \uff34:\n        return self\n"),
                _module(MERGE_CONVERTED),
                marks=pytest.mark.xfail(
                    strict=True,
                    raises=AssertionError,
                    reason="libcst does not normalise names, see https://github.com/Instagram/LibCST/issues/1514.",
                ),
                id="name-spelled-in-two-ways",
            ),
        ],
    )
    def test_replaces_the_type_variable_by_self(self, mocker: MockerFixture, source: str, expected: str) -> None:
        """A TypeVar that annotates self or cls becomes Self in the other annotations, and self or cls loses its annotation.

        Default values and parameter names stay as they are. A type parameter of the method is removed. A missing import
        of Self goes in an `if TYPE_CHECKING:` block, and annotations are imported from `__future__` when Self is not bound
        before the class.
        """
        assert_that(run_recipe(mocker, source), equal_to(expected))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param('from typing import TypeVar\n\nT = TypeVar("T")\n\n\ndef first(x: T) -> T:\n    return x\n', id="function"),
            pytest.param(_module("    @staticmethod\n    def first(x: T) -> T:\n        return x\n"), id="staticmethod"),
            pytest.param(
                _module("    def outer(self) -> None:\n        def first(x: T) -> T:\n            return x\n"),
                id="function-in-a-method",
            ),
            pytest.param(_module(COPY, typevar='T = TypeVar("T", int, str)'), id="constraints"),
            pytest.param(_module(COPY, typevar='T = TypeVar("T", bound=int)'), id="other-bound"),
            pytest.param(_module(COPY, typevar='T = TypeVar("T", bound="Shape", covariant=True)'), id="bound-and-another-keyword"),
            pytest.param(
                f'{SELF_IMPORTED}import shapes\n\nT = TypeVar("T", bound=shapes.Base)\n\n\nclass Shape(list[int]):\n{COPY}',
                id="other-bound-with-a-dot",
            ),
            pytest.param(f'{SELF_IMPORTED}\nT = TypeVar("T", bound="Meta")\n\n\nclass Meta(type):\n{COPY}', id="metaclass"),
            pytest.param(f"{SELF_IMPORTED}from abc import ABCMeta\n\n\nclass Meta(ABCMeta):\n{COPY_GENERIC}", id="metaclass-from-abc"),
            pytest.param(f"{SELF_IMPORTED}\n\nclass Meta((type)):\n{COPY_GENERIC}", id="metaclass-in-parentheses"),
            pytest.param(
                f"{SELF_IMPORTED}import abc\n\n\nclass Meta((abc.ABCMeta)):\n{COPY_GENERIC}", id="metaclass-attribute-in-parentheses"
            ),
            pytest.param(
                f"{SELF_IMPORTED}\n\nclass Meta(type): ...\n\n\nclass SubMeta(Meta):\n{COPY_GENERIC}", id="subclass-of-a-metaclass"
            ),
            pytest.param(
                f"{SELF_IMPORTED}\n\nclass Meta(type):\n{COPY_GENERIC}\n\nclass Outer:\n    class Meta: ...\n",
                id="metaclass-with-the-name-of-another-class",
            ),
            pytest.param(_module(f'    T = TypeVar("T", "Shape", int)\n\n{COPY}'), id="type-variable-in-the-class"),
            pytest.param(
                f'{SELF_IMPORTED}\nT = TypeVar("T")\n\n\ndef make[T: (int, str)](value: T) -> None:\n'
                "    class Shape:\n        def copy(self: T) -> T:\n            return self\n",
                id="type-parameter-of-a-function-around-the-class",
            ),
            pytest.param(
                f'from typing import Generic, Self, TypeVar\n\nT = TypeVar("T")\n\n\nclass Box(Generic[T]):\n{COPY}',
                id="generic-class",
            ),
            pytest.param(f'{SELF_IMPORTED}\nT = TypeVar("T")\n\n\nclass Box[T]:\n{COPY}', id="class-with-a-type-parameter"),
            pytest.param(f"from typing import Self\n\nfrom shapes import T\n\n\nclass Shape:\n{COPY}", id="imported-type-variable"),
            pytest.param(
                _module(
                    "    def copy(self: T) -> T:\n        return cast(T, self)\n",
                    SELF_TYPE_CHECKING_FUTURE.replace("TypeVar", "TypeVar, cast"),
                ),
                id="type-variable-in-the-body",
            ),
            pytest.param(
                _module('    def extend(self: T, others: "list[T]") -> T:\n        return self\n'),
                id="type-variable-in-a-string",
            ),
            pytest.param(
                _module(
                    '    def copy(self: T, mode: Literal["T"]) -> T:\n        return self\n', "from typing import Literal, Self, TypeVar\n"
                ),
                id="literal-with-the-name",
            ),
            pytest.param(
                _module('    def copy(self: T, size: Annotated[int, "T"]) -> T:\n        return self\n', ANNOTATED_IMPORTED),
                id="annotated-metadata-with-the-name",
            ),
            pytest.param(
                _module("    def copy(self: T, size=(T := 1)) -> T:\n        return self\n"), id="type-variable-assigned-in-a-default"
            ),
            pytest.param(f"{_module(COPY)}\n\nT = int\n", id="type-variable-assigned-again"),
            pytest.param(_module(COPY, f"{SELF_NOT_IMPORTED}\nfrom mylib import Self\n"), id="other-self"),
            pytest.param(f"{_module(COPY)}\n\nSelf = int\n", id="self-assigned-again"),
            pytest.param(_generic_module(COPY_GENERIC) + "\n\ntry: ...\nexcept ValueError as Self: ...\n", id="self-as-an-exception"),
            pytest.param(f"from typing import Self\n\n\nclass Shape[Self]:\n{COPY_GENERIC}", id="self-as-a-type-parameter"),
            pytest.param(
                _generic_module("    def copy[T, Self](self: T, other: Self) -> T:\n        return self\n"),
                id="self-as-a-type-parameter-of-the-method",
            ),
            pytest.param(
                _generic_module("    def copy[T: (Shape, int)](self: T) -> T:\n        return self\n"), id="type-parameter-constraints"
            ),
            pytest.param(_generic_module("    def copy[T: int](self: T) -> T:\n        return self\n"), id="type-parameter-other-bound"),
            pytest.param(_generic_module("    def copy[T = Shape](self: T) -> T:\n        return self\n"), id="type-parameter-default"),
            pytest.param(_generic_module("    def copy[*T](self: T) -> T:\n        return self\n"), id="type-variable-tuple"),
            pytest.param(
                _generic_module("    def copy[T](self: T) -> T:\n        copied: T = self\n        return copied\n"),
                id="type-parameter-in-the-body",
            ),
            pytest.param(
                _generic_module("    def pair[T, U: list[T]](self: T, other: U) -> T:\n        return self\n"),
                id="type-parameter-in-another-type-parameter",
            ),
        ],
    )
    def test_leaves_the_code_unchanged(self, mocker: MockerFixture, source: str) -> None:
        """A method that SelfType cannot rewrite safely stays as it is.

        That is a function outside a class, a static method, a method of a metaclass or of a class that is generic over
        the TypeVar, a TypeVar with constraints, another bound or another file, a TypeVar whose name a class or function
        around the method binds or that is bound twice, a TypeVar used in the body, in a string with more than its name,
        in a Literal or in the metadata of Annotated, and a Self that is not typing's. A type parameter of the method
        must also be a TypeVar without a default that no other type parameter uses.
        """
        assert_that(run_recipe(mocker, source), equal_to(source))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(
                _module(COPY + MERGE),
                [Outcome("Shape.copy", changed=True), Outcome("Shape.merge", changed=True)],
                id="two-methods",
            ),
            pytest.param(_generic_module("    def copy[*T](self: T) -> T:\n        return self\n"), [], id="no-type-variable"),
        ],
    )
    def test_outcomes_list_each_converted_method(self, mocker: MockerFixture, source: str, expected: list[Outcome]) -> None:
        """Each converted method is one changed outcome, named after its class and itself."""
        assert_that(run_in_memory(mocker, source).outcomes, equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "reason"),
        [
            pytest.param(f"{_module(COPY)}\n\nSelf = int\n", UnsafeReason.SELF_ALREADY_BOUND, id="other-self"),
            pytest.param(f"{_module(COPY)}\n\nT = int\n", UnsafeReason.TYPE_VARIABLE_BOUND_TWICE, id="assigned-again"),
            pytest.param(
                f'{SELF_IMPORTED}\nT = TypeVar("T")\n\n\nclass Shape(type):\n{COPY}', UnsafeReason.CLASS_IS_METACLASS, id="metaclass"
            ),
            pytest.param(f"{SELF_IMPORTED}\n\nclass Shape[T]:\n{COPY}", UnsafeReason.CLASS_IS_GENERIC, id="generic-class"),
            pytest.param(
                f'from typing import Generic, Self, TypeVar\n\nT = TypeVar("T")\n\n\nclass Shape(Generic[T]):\n{COPY}',
                UnsafeReason.CLASS_IS_GENERIC,
                id="generic-base",
            ),
            pytest.param(
                "def make[T]() -> None:\n    class Shape:\n        def copy(self: T) -> T: ...\n",
                UnsafeReason.BELONGS_TO_OUTER_SCOPE,
                id="type-parameter-of-a-function-around-it",
            ),
            pytest.param(_module(COPY, typevar='T = TypeVar("T", int, str)'), UnsafeReason.HAS_CONSTRAINTS_OR_DEFAULT, id="constraints"),
            pytest.param(
                _generic_module("    def copy[T = Shape](self: T) -> T: ...\n"), UnsafeReason.HAS_CONSTRAINTS_OR_DEFAULT, id="default"
            ),
            pytest.param(_module(COPY, typevar='T = TypeVar("T", bound=int)'), UnsafeReason.BOUND_NOT_THE_CLASS, id="other-bound"),
            pytest.param(
                _generic_module("    def copy[T, U: list[T]](self: T, other: U) -> T: ...\n"),
                UnsafeReason.USED_BY_OTHER_TYPE_PARAMETER,
                id="other-type-parameter",
            ),
            pytest.param(_module("    def copy(self: T) -> T:\n        return cast(T, self)\n"), UnsafeReason.USED_IN_BODY, id="body"),
            pytest.param(
                _module("    def copy(self: T, size: Annotated[int, T]) -> T: ...\n", ANNOTATED_IMPORTED),
                UnsafeReason.USED_AS_VALUE,
                id="value",
            ),
            pytest.param(
                _module('    def copy(self: T, other: "list[T]") -> T: ...\n'), UnsafeReason.USE_NOT_RENAMEABLE, id="longer-string"
            ),
        ],
    )
    def test_outcome_says_why_a_method_stays(self, mocker: MockerFixture, source: str, reason: UnsafeReason) -> None:
        """A method with a TypeVar as the type of self and as return type that stays unchanged is one outcome, with the reason."""
        assert_that(run_in_memory(mocker, source).outcomes, equal_to([Outcome("Shape.copy", changed=False, reason=reason)]))

    def test_leaves_a_file_with_a_byte_order_mark_unchanged(self, tmp_path: Path) -> None:
        """A method in a file that starts with a UTF-8 byte order mark stays as it is."""
        source = f"\ufeff{_module(COPY)}"
        file = tmp_path / "shapes.py"
        file.write_text(source)
        recipe = SelfType(file)
        recipe.run()
        assert_that(file.read_text(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([Outcome("Shape.copy", changed=False, reason=UnsafeReason.FILE_HAS_BYTE_ORDER_MARK)]))

    @pytest.mark.parametrize(
        ("min_python", "imports"),
        [
            pytest.param((3, 13), SELF_TYPE_CHECKING_FUTURE, id="evaluated-annotations"),
            pytest.param((3, 14), SELF_TYPE_CHECKING, id="deferred-annotations"),
        ],
    )
    def test_adds_future_annotations_below_python_3_14(self, mocker: MockerFixture, min_python: tuple[int, int], imports: str) -> None:
        """Annotations are only imported from `__future__` for a version that evaluates them when it defines a function."""
        recipe = run_in_memory(mocker, _module(COPY, SELF_TYPE_CHECKING), min_python)
        assert_that(recipe.apply_to_string(), equal_to(_module(COPY_CONVERTED, imports)))

    @pytest.mark.parametrize("source", SAFETY_SOURCES)
    def test_converted_code_keeps_its_types(self, mocker: MockerFixture, tmp_path: Path, source: str) -> None:
        """Pyright reports the same types and errors for the code before and after the recipe."""
        converted = run_recipe(mocker, source)
        before = _type_check(source, tmp_path)
        assert_that(converted, not_(equal_to(source)))
        assert_that(before, has_item(has_property("severity", "error")))
        assert_that(_type_check(converted, tmp_path), equal_to(before))

    @pytest.mark.parametrize("source", SAFETY_SOURCES)
    def test_converted_annotations_evaluate(self, mocker: MockerFixture, tmp_path: Path, source: str) -> None:
        """The annotations of the converted methods can be evaluated when the class is defined."""
        converted = run_recipe(mocker, source)
        assert_that(converted, not_(equal_to(source)))
        assert_that(_evaluated_annotations(_define_shape(converted, tmp_path)), only_contains(has_key("return")))
