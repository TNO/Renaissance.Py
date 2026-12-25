# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for ConvertTypeParameters.

Pyright shows that a conversion keeps the types, and that a function cannot mix old and new type variables.
"""

import json
lazy from pathlib import Path

import pyright
import pytest
from hamcrest import assert_that, contains_string, empty, equal_to, has_item, not_

from renaissance.recipes.convert_type_parameters import ConvertTypeParameters
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.type_parameter_rules import UnsafeReason

IMPORTS = (
    "from collections.abc import Callable\nimport typing\nfrom typing import AnyStr, Generic, ParamSpec, TypeVar, TypeVarTuple, Unpack\n\n"
)
DECLARE_T = 'T = TypeVar("T")\n'
DECLARE_U = 'U = TypeVar("U")\n'
DECLARE_DEFAULT = 'D = TypeVar("D", default=int)\n'
DECLARATION = f"{IMPORTS}{DECLARE_T}\n\n"
# Each kind of conversion, with a call whose type depends on it.
TYPED_SOURCE = """from collections.abc import Callable
from typing import Generic, ParamSpec, TypeVar, TypeVarTuple, reveal_type

T = TypeVar("T")
U = TypeVar("U")
N = TypeVar("N", bound=int)
C = TypeVar("C", int, str)
D = TypeVar("D", default=int)
P = ParamSpec("P")
Ts = TypeVarTuple("Ts")


class Box(Generic[T]):
    def __init__(self, item: T) -> None: ...
    def pair(self, x: T, y: U) -> tuple[T, U]: ...


def outer(x: T) -> T:
    def inner(y: T, z: U) -> tuple[T, U]: ...

    return inner(x, "a")[0]


def bounded(x: N) -> N: ...
def constrained(x: C) -> C: ...
def defaulted(x: list[D] | None = None) -> D: ...
def called(f: Callable[P, T]) -> Callable[P, list[T]]: ...
def packed(*args: *Ts) -> tuple[*Ts]: ...


reveal_type(Box(1).pair(2, "a"))
reveal_type(outer(1))
reveal_type(bounded(True))
reveal_type(constrained("a"))
reveal_type(defaulted())
reveal_type(called(bounded))
reveal_type(packed(1, "a"))
bounded("a")
constrained(1.5)
"""


def _run(source: str, directory: Path, min_python: tuple[int, int] = (3, 12)) -> ConvertTypeParameters:
    """Run the recipe in memory on a file in directory with source, for a project with min_python; return the recipe."""
    file = directory / "x.py"
    file.write_text(source)
    recipe = ConvertTypeParameters(file)
    recipe.in_memory = True
    recipe.min_python = min_python
    recipe.run()
    return recipe


def _type_check(source: str, directory: Path) -> list[str]:
    """Return the message of each type and error that pyright reports for source."""
    (directory / "module.py").write_text(source)
    result = pyright.run("--outputjson", "--pythonversion", "3.13", "module.py", capture_output=True, text=True, cwd=directory)
    output = str(result.stdout)
    return [item["message"] for item in json.loads(output[output.index("{") :])["generalDiagnostics"]]


class TestConvertTypeParameters:
    """Tests for ConvertTypeParameters.run."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param("def first(x: T) -> T: ...\n", "def first[T](x: T) -> T: ...\n", id="function"),
            pytest.param("async def first(x: T) -> T: ...\n", "async def first[T](x: T) -> T: ...\n", id="async-function"),
            pytest.param("def first(x: list[T]) -> int: ...\n", "def first[T](x: list[T]) -> int: ...\n", id="only-a-parameter"),
            pytest.param("def first() -> list[T]: ...\n", "def first[T]() -> list[T]: ...\n", id="only-the-return-type"),
            pytest.param('def first(x: "list[T]") -> "T": ...\n', 'def first[T](x: "list[T]") -> "T": ...\n', id="strings"),
            pytest.param(
                "class Shape:\n    def first(self, x: T) -> T: ...\n",
                "class Shape:\n    def first[T](self, x: T) -> T: ...\n",
                id="method",
            ),
            pytest.param(
                "def first(x: T) -> T: ...\ndef last(x: T) -> T: ...\n",
                "def first[T](x: T) -> T: ...\ndef last[T](x: T) -> T: ...\n",
                id="two-functions",
            ),
        ],
    )
    def test_adds_a_type_parameter(self, tmp_path: Path, source: str, expected: str) -> None:
        """Each function with the TypeVar in its signature gets a type parameter, and the declaration stays."""
        assert_that(_run(DECLARATION + source, tmp_path).apply_to_string(), equal_to(DECLARATION + expected))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(
                "def outer(x: T) -> T:\n    def inner(y: T) -> T: ...\n",
                "def outer[T](x: T) -> T:\n    def inner(y: T) -> T: ...\n",
                id="both-signatures",
            ),
            pytest.param(
                "def outer(x: int) -> int:\n    def inner(y: T) -> T: ...\n",
                "def outer(x: int) -> int:\n    def inner[T](y: T) -> T: ...\n",
                id="only-the-inner-signature",
            ),
        ],
    )
    def test_converts_the_outermost_function_that_uses_the_name(self, tmp_path: Path, source: str, expected: str) -> None:
        """A function inside a converted one sees its type parameter, so it does not get its own."""
        assert_that(_run(DECLARATION + source, tmp_path).apply_to_string(), equal_to(DECLARATION + expected))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("def first[T](x: T) -> T: ...\n", id="own-type-parameter"),
            pytest.param("class Box[T]:\n    def first(self, x: T) -> T: ...\n", id="type-parameter-of-the-class"),
            pytest.param("def first(x: int) -> None:\n    y: list[T] = []\n", id="used-only-in-the-body"),
            pytest.param("Pair = tuple[T, T]\n", id="type-alias"),
        ],
    )
    def test_ignores_code_without_the_name_in_a_signature(self, tmp_path: Path, source: str) -> None:
        """Code that does not use the declared TypeVar in a signature is not changed and has no outcome."""
        recipe = _run(DECLARATION + source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(DECLARATION + source))
        assert_that(recipe.outcomes, empty())

    def test_leaves_a_method_of_a_generic_class_unchanged(self, tmp_path: Path) -> None:
        """In a class that is generic over the TypeVar, the methods use the type parameter of the class."""
        source = f"{DECLARATION}class Box(Generic[T]):\n    def first(self, x: T) -> T: ...\n"
        recipe = _run(source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=False, reason=UnsafeReason.CLASS_IS_GENERIC)]))

    def test_records_each_converted_function(self, tmp_path: Path) -> None:
        """A converted function is a changed outcome with its name."""
        recipe = _run(f"{DECLARATION}def first(x: T) -> T: ...\n", tmp_path)
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=True)]))

    @pytest.mark.parametrize(
        ("declaration", "expected"),
        [
            pytest.param('T = TypeVar("T", bound=int)', "def first[T: int](x: T) -> T: ...\n", id="bound"),
            pytest.param('T = TypeVar("T", bound="Shape")', 'def first[T: "Shape"](x: T) -> T: ...\n', id="bound-in-a-string"),
            pytest.param('T = TypeVar("T", int, str)', "def first[T: (int, str)](x: T) -> T: ...\n", id="constraints"),
            pytest.param('T = TypeVar("T", default=int)', "def first[T = int](x: T) -> T: ...\n", id="default"),
            pytest.param('T = TypeVar("T", covariant=True)', "def first[T](x: T) -> T: ...\n", id="variance"),
            pytest.param('T = TypeVar("T", bound=int, default=int)', "def first[T: int = int](x: T) -> T: ...\n", id="bound-and-default"),
            pytest.param(
                'T = TypeVar("T", int, str, default=int)', "def first[T: (int, str) = int](x: T) -> T: ...\n", id="constraints-and-default"
            ),
            pytest.param('T = TypeVar("T", covariant=True, bound=int)', "def first[T: int](x: T) -> T: ...\n", id="variance-and-bound"),
        ],
    )
    def test_keeps_the_arguments_of_a_type_variable(self, tmp_path: Path, declaration: str, expected: str) -> None:
        """The bound, constraints and default go into the type parameter; variance has no meaning for a function."""
        source = f"{IMPORTS}{declaration}\n"
        recipe = _run(f"{source}def first(x: T) -> T: ...\n", tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(source + expected))

    @pytest.mark.parametrize(
        ("declaration", "function", "expected"),
        [
            pytest.param(
                'P = ParamSpec("P")',
                "def run(f: Callable[P, int], *args: P.args, **kwargs: P.kwargs) -> int: ...\n",
                "def run[**P](f: Callable[P, int], *args: P.args, **kwargs: P.kwargs) -> int: ...\n",
                id="param-spec",
            ),
            pytest.param(
                'P = ParamSpec("P", default=[int, str])',
                "def run(f: Callable[P, int]) -> int: ...\n",
                "def run[**P = [int, str]](f: Callable[P, int]) -> int: ...\n",
                id="param-spec-with-a-default",
            ),
            pytest.param(
                'Ts = TypeVarTuple("Ts")',
                "def run(*args: *Ts) -> tuple[*Ts]: ...\n",
                "def run[*Ts](*args: *Ts) -> tuple[*Ts]: ...\n",
                id="type-var-tuple",
            ),
            pytest.param(
                'Ts = TypeVarTuple("Ts", default=Unpack[tuple[int]])',
                "def run(*args: *Ts) -> None: ...\n",
                "def run[*Ts = Unpack[tuple[int]]](*args: *Ts) -> None: ...\n",
                id="type-var-tuple-with-a-default",
            ),
        ],
    )
    def test_converts_each_kind_of_type_variable(self, tmp_path: Path, declaration: str, function: str, expected: str) -> None:
        """A ParamSpec becomes `**P` and a TypeVarTuple becomes `*Ts`."""
        source = f"{IMPORTS}{declaration}\n"
        recipe = _run(source + function, tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(source + expected))

    def test_keeps_a_function_when_the_project_cannot_use_a_default(self, tmp_path: Path) -> None:
        """A type parameter with a default is a syntax error before Python 3.13."""
        source = f'{IMPORTS}T = TypeVar("T", default=int)\ndef first(x: T) -> T: ...\n'
        recipe = _run(source, tmp_path, min_python=(3, 12))
        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=False, reason=UnsafeReason.DEFAULT_NEEDS_NEWER_PYTHON)]))

    @pytest.mark.parametrize(
        ("declarations", "source", "expected"),
        [
            pytest.param(
                DECLARE_T + DECLARE_U,
                "def pair(x: T, y: U) -> tuple[T, U]: ...\n",
                "def pair[T, U](x: T, y: U) -> tuple[T, U]: ...\n",
                id="two-type-variables",
            ),
            pytest.param(
                DECLARE_U + DECLARE_T,
                "def pair(x: T, y: U) -> tuple[T, U]: ...\n",
                "def pair[U, T](x: T, y: U) -> tuple[T, U]: ...\n",
                id="order-of-the-declarations",
            ),
            pytest.param(
                DECLARE_T,
                "def pair[U](x: U, y: T) -> T: ...\n",
                "def pair[U, T](x: U, y: T) -> T: ...\n",
                id="existing-type-parameter",
            ),
            pytest.param(
                DECLARE_DEFAULT + DECLARE_U,
                "def pair(x: D, y: U) -> D: ...\n",
                "def pair[U, D = int](x: D, y: U) -> D: ...\n",
                id="default-last",
            ),
            pytest.param(
                DECLARE_T,
                "def pair[D = int](x: D, y: T) -> D: ...\n",
                "def pair[T, D = int](x: D, y: T) -> D: ...\n",
                id="existing-default-last",
            ),
        ],
    )
    def test_puts_all_type_parameters_in_one_bracket(self, tmp_path: Path, declarations: str, source: str, expected: str) -> None:
        """The new type parameters follow the existing ones, and those with a default come last, as Python requires."""
        recipe = _run(IMPORTS + declarations + source, tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(IMPORTS + declarations + expected))
        assert_that(recipe.outcomes, equal_to([Outcome("pair", changed=True)]))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(
                "class Box(Generic[T]):\n    def pair(self, x: T, y: U) -> tuple[T, U]: ...\n",
                "class Box(Generic[T]):\n    def pair[U](self, x: T, y: U) -> tuple[T, U]: ...\n",
                id="generic-class",
            ),
            pytest.param(
                "def outer(x: T) -> T:\n    def inner(y: T, z: U) -> U: ...\n",
                "def outer[T](x: T) -> T:\n    def inner[U](y: T, z: U) -> U: ...\n",
                id="function",
            ),
            pytest.param(
                "class Box(Base, marker=T):\n    def pair(self, x: T, y: U) -> U: ...\n",
                "class Box(Base, marker=T):\n    def pair[T, U](self, x: T, y: U) -> U: ...\n",
                id="class-keyword",
            ),
        ],
    )
    def test_adds_only_what_the_code_around_a_function_does_not_have(self, tmp_path: Path, source: str, expected: str) -> None:
        """A function does not get a type parameter that the class or function around it has already."""
        declarations = IMPORTS + DECLARE_T + DECLARE_U
        assert_that(_run(declarations + source, tmp_path).apply_to_string(), equal_to(declarations + expected))

    def test_keeps_a_function_when_one_of_its_type_variables_has_to_stay(self, tmp_path: Path) -> None:
        """A function cannot mix old and new type variables; another function with the same type variable is converted."""
        declarations = IMPORTS + DECLARE_DEFAULT + DECLARE_U
        mixed = "def pair(x: D, y: U) -> D: ...\n"
        recipe = _run(f"{declarations}def last(x: U) -> U: ...\n{mixed}", tmp_path, min_python=(3, 12))
        assert_that(recipe.apply_to_string(), equal_to(f"{declarations}def last[U](x: U) -> U: ...\n{mixed}"))
        kept = Outcome("pair", changed=False, reason=UnsafeReason.DEFAULT_NEEDS_NEWER_PYTHON)
        assert_that(recipe.outcomes, equal_to([Outcome("last", changed=True), kept]))

    def test_uses_the_name_of_the_variable(self, tmp_path: Path) -> None:
        """The type parameter gets the name that the code uses, not the one in the string."""
        source = f'{IMPORTS}V = TypeVar("W")\n'
        recipe = _run(f"{source}def first(x: V) -> V: ...\n", tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(f"{source}def first[V](x: V) -> V: ...\n"))

    @pytest.mark.parametrize(
        ("declaration", "reason"),
        [
            pytest.param('T = TypeVar("T", **options)', UnsafeReason.ARGUMENT_RUNS_CODE, id="unpacked-keywords"),
            pytest.param('T = TypeVar("T", *types)', UnsafeReason.ARGUMENT_RUNS_CODE, id="unpacked-constraints"),
            pytest.param('T = TypeVar("T", bound=make())', UnsafeReason.ARGUMENT_RUNS_CODE, id="call"),
            pytest.param('T = TypeVar("T", color=int)', UnsafeReason.ARGUMENT_NOT_SUPPORTED, id="unknown-keyword"),
            pytest.param('T = TypeVar("T", bound=None)', UnsafeReason.ARGUMENT_NOT_SUPPORTED, id="bound-none"),
            pytest.param('T = ParamSpec("T", bound=int)', UnsafeReason.ARGUMENT_NOT_SUPPORTED, id="bound-of-a-param-spec"),
            pytest.param('T = TypeVar("T")\nT = TypeVar("T")', UnsafeReason.TYPE_VARIABLE_BOUND_TWICE, id="declared-twice"),
            pytest.param('T = TypeVar("T")\nif typing:\n    T = int', UnsafeReason.TYPE_VARIABLE_BOUND_TWICE, id="assigned-again"),
            pytest.param('def TypeVar(name): ...\nT = TypeVar("T")', UnsafeReason.CONSTRUCTOR_NOT_FROM_TYPING, id="other-constructor"),
        ],
    )
    def test_keeps_a_function_when_its_type_variable_is_not_plain(self, tmp_path: Path, declaration: str, reason: UnsafeReason) -> None:
        """A function stays when a type parameter cannot say the same as the declaration of its type variable."""
        source = f"{IMPORTS}{declaration}\ndef first(x: T) -> T: ...\n"
        recipe = _run(source, tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=False, reason=reason)]))

    @pytest.mark.parametrize(
        ("source", "reason"),
        [
            pytest.param("@register(T)\ndef first(x: T) -> T: ...\n", UnsafeReason.READ_BY_DECORATOR_OR_DEFAULT, id="decorator"),
            pytest.param("def first(x: T, y=T) -> T: ...\n", UnsafeReason.READ_BY_DECORATOR_OR_DEFAULT, id="default-value"),
            pytest.param("def first(x: T) -> bool:\n    return T is original\n", UnsafeReason.USED_IN_BODY, id="body"),
            pytest.param("def first(x: T) -> object:\n    return registry[T]\n", UnsafeReason.USED_IN_BODY, id="subscript-in-body"),
            pytest.param("def first(x: T) -> T:\n    def inner(y=T): ...\n", UnsafeReason.USED_IN_BODY, id="default-value-in-body"),
            pytest.param(
                "def cast(kind, value): ...\ndef first(x: T) -> T:\n    return cast(T, x)\n", UnsafeReason.USED_IN_BODY, id="own-cast"
            ),
            pytest.param(
                "def first(x: T) -> T:\n    return typing.cast(check(T), x)\n", UnsafeReason.USED_IN_BODY, id="call-in-the-type-of-a-cast"
            ),
            pytest.param(
                "import casts as typing\ndef first(x: T) -> T:\n    return typing.cast(T, x)\n",
                UnsafeReason.USED_IN_BODY,
                id="cast-of-another-module",
            ),
            pytest.param("def first(x: T, y: AnyStr) -> T: ...\n", UnsafeReason.USES_OTHER_TYPE_VARIABLE, id="any-str"),
            pytest.param("def first(x: T, y: typing.AnyStr) -> T: ...\n", UnsafeReason.USES_OTHER_TYPE_VARIABLE, id="any-str-attribute"),
            pytest.param(
                'V = typing.TypeVar("V")\ndef first(x: T, y: V) -> T: ...\n',
                UnsafeReason.USES_OTHER_TYPE_VARIABLE,
                id="constructor-attribute",
            ),
            pytest.param(
                'class Box:\n    V = TypeVar("V")\n    def first(self, x: T, y: V) -> T: ...\n',
                UnsafeReason.USES_OTHER_TYPE_VARIABLE,
                id="declared-in-a-class",
            ),
            pytest.param(
                'V = TypeVar("V", default=T)\ndef first(x: V) -> V: ...\n',
                UnsafeReason.USES_OTHER_TYPE_VARIABLE,
                id="default-of-another-type-variable",
            ),
            pytest.param(
                'B = TypeVar("B", bound=Shape)\nclass Box:\n    Shape = int\n    def first(self, x: B) -> B: ...\n',
                UnsafeReason.NAME_HAS_OTHER_MEANING,
                id="bound-with-the-name-of-an-attribute",
            ),
            pytest.param(
                'B = TypeVar("B", bound="list[int]")\nclass Box:\n    def list(self) -> None: ...\n    def first(self, x: B) -> B: ...\n',
                UnsafeReason.NAME_HAS_OTHER_MEANING,
                id="bound-with-the-name-of-a-method",
            ),
            pytest.param(
                'B = TypeVar("B", bound=Shape)\ndef first[Shape](x: B, y: Shape) -> B: ...\n',
                UnsafeReason.NAME_HAS_OTHER_MEANING,
                id="bound-with-the-name-of-a-type-parameter",
            ),
            pytest.param(
                'Bound = int\nB = TypeVar("B", bound=Bound)\nBound = str\ndef first(x: B) -> B: ...\n',
                UnsafeReason.NAME_HAS_OTHER_MEANING,
                id="bound-assigned-again",
            ),
            pytest.param(
                'B = TypeVar("B", bound=list)\ndef list() -> None: ...\ndef first(x: B) -> B: ...\n',
                UnsafeReason.NAME_HAS_OTHER_MEANING,
                id="bound-with-the-name-of-a-later-function",
            ),
        ],
    )
    def test_keeps_a_function_when_a_type_parameter_can_change_its_meaning(self, tmp_path: Path, source: str, reason: UnsafeReason) -> None:
        """A function stays when it uses the type variable at runtime, mixes it with others, or gives its bound another meaning."""
        recipe = _run(DECLARATION + source, tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(DECLARATION + source))
        kept = [outcome for outcome in recipe.outcomes if outcome.subject == "first"]
        assert_that(kept, equal_to([Outcome("first", changed=False, reason=reason)]))

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param("    y: list[T] = [x]\n", id="annotation"),
            pytest.param("    from typing import cast\n    return cast(T, x)\n", id="cast"),
            pytest.param("    return typing.cast(list[T], x)\n", id="cast-attribute"),
            pytest.param("    import typing as t\n    return t.cast(T, x)\n", id="cast-attribute-of-renamed-module"),
            pytest.param('    return cast("T", x)\n', id="cast-with-string"),
        ],
    )
    def test_converts_a_function_with_the_name_as_a_type_in_its_body(self, tmp_path: Path, body: str) -> None:
        """An annotation or the type of a cast in the body does not need the declared TypeVar."""
        actual = _run(f"{DECLARATION}def first(x: T) -> T:\n{body}", tmp_path).apply_to_string()
        assert_that(actual, equal_to(f"{DECLARATION}def first[T](x: T) -> T:\n{body}"))

    def test_converts_a_function_when_the_class_in_the_bound_comes_later(self, tmp_path: Path) -> None:
        """A bound in a string can name a class that the file defines after the declaration."""
        source = f'{IMPORTS}B = TypeVar("B", bound="Shape")\nclass Shape: ...\n'
        actual = _run(f"{source}def first(x: B) -> B: ...\n", tmp_path).apply_to_string()
        assert_that(actual, equal_to(f'{source}def first[B: "Shape"](x: B) -> B: ...\n'))

    def test_uses_another_type_parameter_as_default(self, tmp_path: Path) -> None:
        """A default can name another type variable when the function gets that one too."""
        source = f'{DECLARATION}V = TypeVar("V", default=T)\n'
        recipe = _run(f"{source}def first(x: V, y: T) -> V: ...\n", tmp_path, min_python=(3, 13))
        assert_that(recipe.apply_to_string(), equal_to(f"{source}def first[T, V = T](x: V, y: T) -> V: ...\n"))

    def test_leaves_a_file_with_a_byte_order_mark_unchanged(self, tmp_path: Path) -> None:
        """A function in a file that starts with a UTF-8 byte order mark stays as it is."""
        source = f"\ufeff{DECLARATION}def first(x: T) -> T: ...\n"
        file = tmp_path / "shapes.py"
        file.write_text(source)
        recipe = ConvertTypeParameters(file)
        recipe.run()
        assert_that(file.read_text(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([Outcome("first", changed=False, reason=UnsafeReason.FILE_HAS_BYTE_ORDER_MARK)]))

    def test_converted_code_keeps_its_types(self, tmp_path: Path) -> None:
        """Pyright reports the same types and errors for the code before and after the recipe."""
        converted = _run(TYPED_SOURCE, tmp_path, min_python=(3, 13)).apply_to_string()
        before = _type_check(TYPED_SOURCE, tmp_path)
        assert_that(converted, not_(equal_to(TYPED_SOURCE)))
        assert_that(before, has_item(contains_string("not assignable")))
        assert_that(_type_check(converted, tmp_path), equal_to(before))

    def test_a_function_cannot_mix_old_and_new_type_variables(self, tmp_path: Path) -> None:
        """Pyright rejects a function with a type parameter of its own that also uses a declared TypeVar."""
        messages = _type_check(f"{DECLARATION}def first[U](x: T, y: U) -> U: ...\n", tmp_path)
        assert_that(messages, has_item(contains_string('"T" is not included in the type parameter list')))

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="The recipe does not read the file that declares an imported name.")
    def test_keeps_a_function_that_also_uses_an_imported_type_variable(self, tmp_path: Path) -> None:
        """A function that would mix a new type parameter with an imported TypeVar stays."""
        source = f"from shapes import V\n{DECLARATION}def first(x: T, y: V) -> V: ...\n"
        assert_that(_run(source, tmp_path).apply_to_string(), equal_to(source))
