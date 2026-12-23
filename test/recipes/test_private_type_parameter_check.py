# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the PrivateTypeParameterCheck recipe.

Pyright, set to Python 3.12, compares the code before and after the recipe.
"""

import json
import runpy
import textwrap
import typing
from typing import NamedTuple
lazy from pathlib import Path

import pyright
import pytest
from hamcrest import assert_that, contains_inanyorder, equal_to, not_, same_instance

from renaissance.recipes.outcome import Outcome
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.recipes.type_parameter_rules import UnsafeReason

NOT_FREE = UnsafeReason.NEW_NAME_NOT_FREE
NOT_REWRITABLE = UnsafeReason.USE_NOT_RENAMEABLE
READ_OUTSIDE = UnsafeReason.READ_BY_DECORATOR_OR_DEFAULT
NAMES_ARE_NOT_NORMALISED = pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="libcst does not normalise names, see https://github.com/Instagram/LibCST/issues/1514."
)
PYRIGHT_CONFIG = '{"typeCheckingMode": "standard", "pythonVersion": "3.12"}\n'

CAPTURED_OUTER_NAME = """\
T = 1

def f[_T](x: _T) -> _T:
    return T
"""
PARAMETER_WITH_THE_NEW_NAME = """\
def f[_T](T: int) -> str:
    return type(_T).__name__
"""
GLOBAL_WITH_THE_NEW_NAME = """\
T = 1

def f[_T](x: int) -> str:
    global T
    return type(_T).__name__
"""
NONLOCAL_WITH_THE_NEW_NAME = """\
def outer():
    T = 1
    def f[_T](x: _T):
        def inner():
            nonlocal T
"""
OUTER_NAME_IN_A_DEFAULT = """\
_T = 1

def f[_T](x: _T, y=_T) -> _T: ...
"""
OUTER_NAME_IN_A_DECORATOR = """\
_T = 1

@decorator(_T)
def f[_T](x: _T) -> _T: ...
"""


class _Diagnostic(NamedTuple):
    """One pyright finding, without the file it was found in."""

    line: int
    severity: str
    message: str


def _type_check(source: str, directory: Path) -> list[_Diagnostic]:
    """Return every diagnostic pyright reports for source."""
    (directory / "pyrightconfig.json").write_text(PYRIGHT_CONFIG)
    (directory / "module.py").write_text(source)
    result = pyright.run("--outputjson", "module.py", capture_output=True, text=True, cwd=directory)
    output = str(result.stdout)
    report = json.loads(output[output.index("{") :])
    return [_Diagnostic(item["range"]["start"]["line"] + 1, item["severity"], item["message"]) for item in report["generalDiagnostics"]]


def _run_in_memory(source: str, directory: Path) -> PrivateTypeParameterCheck:
    """Run PrivateTypeParameterCheck in memory on source, written to a file in directory, and return the recipe."""
    file = directory / "x.py"
    file.write_text(source)
    recipe = PrivateTypeParameterCheck(file)
    recipe.in_memory = True
    recipe.run()
    return recipe


def _run_recipe(source: str, directory: Path) -> str:
    """Run PrivateTypeParameterCheck in memory on source, written to a file in directory, and return the resulting code."""
    return _run_in_memory(source, directory).apply_to_string()


def _kept(name: str, reason: UnsafeReason) -> Outcome:
    """Return the outcome of a TypeVar name that keeps its underscore for reason."""
    return Outcome(name, changed=False, reason=reason, kind="TypeVar")


class TestPrivateTypeParameterCheck:
    """Tests for PrivateTypeParameterCheck.run."""

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(
                """\
                def f[_T](x: _T) -> _T:
                    z: _T = x
                    return z
                """,
                """\
                def f[T](x: T) -> T:
                    z: T = x
                    return z
                """,
                id="signature_and_body",
            ),
            pytest.param(
                """\
                def f[_T, _S](x: _T, y: _S) -> _T:
                    return x
                """,
                """\
                def f[T, S](x: T, y: S) -> T:
                    return x
                """,
                id="several_parameters",
            ),
            pytest.param(
                """\
                def f[__T](x: __T) -> __T: ...
                """,
                """\
                def f[T](x: T) -> T: ...
                """,
                id="several_leading_underscores",
            ),
            pytest.param(
                """\
                def f[_T](x: _T) -> _T:
                    def g() -> _T:
                        return x
                    return g()
                """,
                """\
                def f[T](x: T) -> T:
                    def g() -> T:
                        return x
                    return g()
                """,
                id="closure",
            ),
            pytest.param(
                """\
                def f[_T](x: "list[_T]") -> _T: ...
                """,
                """\
                def f[T](x: "list[T]") -> T: ...
                """,
                id="string_annotation",
            ),
            pytest.param(
                """\
                def f[_T](x: 'dict[é, _T]') -> _T: ...
                """,
                """\
                def f[T](x: 'dict[é, T]') -> T: ...
                """,
                id="non_ascii_in_string_annotation",
            ),
            pytest.param(
                """\
                def f[_\uff2b](x: "list[_\uff2b]") -> _\uff2b: ...
                """,
                """\
                def f[K](x: "list[K]") -> K: ...
                """,
                marks=NAMES_ARE_NOT_NORMALISED,
                id="name_that_python_normalises_in_string_annotation",
            ),
            pytest.param(
                """\
                def f[_\uff2b](x: _K) -> _K: ...
                """,
                """\
                def f[K](x: K) -> K: ...
                """,
                marks=NAMES_ARE_NOT_NORMALISED,
                id="name_spelled_in_two_ways",
            ),
            pytest.param(
                """\
                def f[*_Ts](*args: "*_Ts") -> None: ...
                """,
                """\
                def f[*Ts](*args: "*Ts") -> None: ...
                """,
                id="unpacked_in_string_annotation",
            ),
            pytest.param(
                """\
                def f[_T](x: "mod._T | _T") -> _T: ...
                """,
                """\
                def f[T](x: "mod._T | T") -> T: ...
                """,
                id="attribute_with_the_same_name_in_string",
            ),
            pytest.param(
                """\
                def f[_T](x: "Annotated[_T, Field(_T=1)]") -> _T: ...
                """,
                """\
                def f[T](x: "Annotated[T, Field(_T=1)]") -> T: ...
                """,
                id="keyword_argument_with_the_same_name_in_string",
            ),
            pytest.param(
                """\
                def f[_T](x: _T):
                    match x:
                        case [_T]:
                            return _T
                """,
                """\
                def f[T](x: T):
                    match x:
                        case [T]:
                            return T
                """,
                id="match_capture_with_the_same_name",
            ),
            pytest.param(
                """\
                class Box[_T]:
                    def get(self) -> _T: ...
                """,
                """\
                class Box[T]:
                    def get(self) -> T: ...
                """,
                id="class_and_method",
            ),
            pytest.param(
                """\
                class Box[_T]:
                    def put[_U](self, key: _U, value: _T) -> _U: ...
                """,
                """\
                class Box[T]:
                    def put[U](self, key: U, value: T) -> U: ...
                """,
                id="generic_method_in_generic_class",
            ),
            pytest.param(
                """\
                class Box[_T]:
                    def put[_U](self, pair: "dict[_T, _U]") -> None: ...
                """,
                """\
                class Box[T]:
                    def put[U](self, pair: "dict[T, U]") -> None: ...
                """,
                id="string_with_the_type_parameters_of_two_definitions",
            ),
            pytest.param(
                """\
                @decorator
                def f[_T](x: _T):
                    return x
                """,
                """\
                @decorator
                def f[T](x: T):
                    return x
                """,
                id="decorated_without_return_annotation",
            ),
            pytest.param(
                """\
                def f[**_P, *_Ts](c: Callable[_P, int], *args: *_Ts) -> int: ...
                """,
                """\
                def f[**P, *Ts](c: Callable[P, int], *args: *Ts) -> int: ...
                """,
                id="param_spec_and_type_var_tuple",
            ),
            pytest.param(
                """\
                def f[_T: int = bool](x: _T) -> _T: ...
                """,
                """\
                def f[T: int = bool](x: T) -> T: ...
                """,
                id="bound_and_default",
            ),
            pytest.param(
                """\
                def f[_T, _U: list[_T]](x: _U) -> _T: ...
                """,
                """\
                def f[T, U: list[T]](x: U) -> T: ...
                """,
                id="bound_with_another_type_parameter",
            ),
            pytest.param(
                """\
                def f[_T, _U = list[_T]](x: _U) -> _T: ...
                """,
                """\
                def f[T, U = list[T]](x: U) -> T: ...
                """,
                id="default_with_another_type_parameter",
            ),
            pytest.param(
                """\
                class Box[_T]:
                    async def put[_U](self, key: _U, value: _T = None, /, flag: bool = False, *rest: _U, tag: _U, **extra: _T) -> _U: ...
                """,
                """\
                class Box[T]:
                    async def put[U](self, key: U, value: T = None, /, flag: bool = False, *rest: U, tag: U, **extra: T) -> U: ...
                """,
                id="every_kind_of_parameter_in_an_async_method",
            ),
            pytest.param(
                """\
                class Box[_T](Base, metaclass=Meta, **options):
                    a: _T
                """,
                """\
                class Box[T](Base, metaclass=Meta, **options):
                    a: T
                """,
                id="class_with_bases_and_keywords",
            ),
            pytest.param(
                """\
                class Box[_T](Base[_T]): ...
                """,
                """\
                class Box[T](Base[T]): ...
                """,
                id="generic_base",
            ),
            pytest.param(
                """\
                from typing import TypeVar

                _T = TypeVar("_T")

                def f[_T](x: _T) -> _T:
                    return x

                def g(y: _T) -> _T:
                    return y
                """,
                """\
                from typing import TypeVar

                _T = TypeVar("_T")

                def f[T](x: T) -> T:
                    return x

                def g(y: _T) -> _T:
                    return y
                """,
                id="module_level_typevar_with_the_same_name",
            ),
        ],
    )
    def test_renames_a_private_type_parameter_and_its_uses(self, tmp_path: Path, source: str, expected: str) -> None:
        """The leading underscore is dropped from the type parameter and from every use it binds, and nothing else."""
        assert_that(_run_recipe(textwrap.dedent(source), tmp_path), equal_to(textwrap.dedent(expected)))

    @pytest.mark.parametrize(
        ("source", "outcomes"),
        [
            pytest.param("def f[T](x: T) -> T:\n    return x\n", [], id="public_name"),
            pytest.param("def f[_](x: _) -> _: ...\n", [_kept("_", NOT_FREE)], id="no_name_without_the_underscore"),
            pytest.param("def f[_class](x: _class) -> _class: ...\n", [_kept("_class", NOT_FREE)], id="new_name_is_a_keyword"),
            pytest.param(
                "def f[_T, T](x: _T, y: T) -> _T:\n    return x\n",
                [_kept("_T", NOT_FREE)],
                id="new_name_already_a_type_parameter",
            ),
            pytest.param(CAPTURED_OUTER_NAME, [_kept("_T", NOT_FREE)], id="new_name_read_in_the_definition"),
            pytest.param(PARAMETER_WITH_THE_NEW_NAME, [_kept("_T", NOT_FREE)], id="new_name_is_a_parameter"),
            pytest.param(GLOBAL_WITH_THE_NEW_NAME, [_kept("_T", NOT_FREE)], id="new_name_is_declared_global"),
            pytest.param(NONLOCAL_WITH_THE_NEW_NAME, [_kept("_T", NOT_FREE)], id="new_name_is_declared_nonlocal"),
            pytest.param(
                'def f[_T](x: "tuple[_T, (lambda _T: _T)(int)]") -> _T: ...\n',
                [_kept("_T", NOT_REWRITABLE)],
                id="use_in_a_string_that_binds_the_old_name",
            ),
            pytest.param(
                'def f[_T](x: "tuple[_T, (lambda _T: int)(_T=1)]") -> _T: ...\n',
                [_kept("_T", NOT_REWRITABLE)],
                id="use_in_a_string_with_an_unread_parameter_of_the_old_name",
            ),
            pytest.param(
                "def f[_K](x: _K) -> _K:\n    return \uff2b\n",
                [_kept("_K", NOT_FREE)],
                marks=NAMES_ARE_NOT_NORMALISED,
                id="new_name_is_used_in_another_spelling",
            ),
            pytest.param(
                "def f[_T, _U: 'list[_T]'](x: _T, y: _U) -> _T: ...\n",
                [_kept("_T", NOT_REWRITABLE), _kept("_U", NOT_REWRITABLE)],
                id="use_in_a_string_outside_an_annotation",
            ),
            pytest.param(
                "class Box[_T]:\n    def put[T](self, value: _T): ...\n",
                [_kept("_T", NOT_FREE)],
                id="new_name_is_a_nested_type_parameter",
            ),
            pytest.param(
                "class Box[_T]:\n    def put[__T](self, key: __T, value: _T): ...\n",
                [_kept("_T", NOT_FREE), _kept("__T", NOT_FREE)],
                id="nested_names_that_become_the_same",
            ),
            pytest.param(
                "def f[_T](x: \"tuple[_T, list['_T']]\") -> _T: ...\n",
                [_kept("_T", NOT_REWRITABLE)],
                id="use_in_a_string_inside_a_string",
            ),
            pytest.param('def f[_T](x: "list[" "_T]") -> _T: ...\n', [_kept("_T", NOT_REWRITABLE)], id="use_in_a_concatenated_string"),
            pytest.param('def f[_T](x: r"list[_T]") -> _T: ...\n', [_kept("_T", NOT_REWRITABLE)], id="use_in_a_prefixed_string"),
            pytest.param('def f[_T](x: "list[\\x5fT]") -> _T: ...\n', [_kept("_T", NOT_REWRITABLE)], id="use_in_a_string_with_an_escape"),
            pytest.param('def f[_T](x: """list[_T]""") -> _T: ...\n', [_kept("_T", NOT_REWRITABLE)], id="use_in_a_triple_quoted_string"),
            pytest.param(
                'def f[_T](x: """\n    list[_T]\n""") -> _T: ...\n',
                [_kept("_T", NOT_REWRITABLE)],
                id="use_in_a_string_that_starts_with_space",
            ),
            pytest.param(
                'def f[_T, U: """\n    list[_T]\n"""](x: _T, y: U) -> _T: ...\n',
                [_kept("_T", NOT_REWRITABLE)],
                id="use_in_a_bound_that_starts_with_space",
            ),
            pytest.param(OUTER_NAME_IN_A_DEFAULT, [_kept("_T", READ_OUTSIDE)], id="old_name_read_in_a_parameter_default"),
            pytest.param(OUTER_NAME_IN_A_DECORATOR, [_kept("_T", READ_OUTSIDE)], id="old_name_read_in_a_decorator"),
        ],
    )
    def test_leaves_the_code_unchanged(self, tmp_path: Path, source: str, outcomes: list[Outcome]) -> None:
        """Nothing is renamed when the name is public, or when renaming is not safe, and the outcome says why.

        That is when the new name is invalid, taken or would capture a name, a use is in a string that is not a plain
        one-line string, that holds another such string or binds the old name itself, or that is not an annotation, or a
        decorator or parameter default reads the old name.
        """
        recipe = _run_in_memory(source, tmp_path)

        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, contains_inanyorder(*outcomes))

    def test_leaves_a_file_with_a_byte_order_mark_unchanged(self, tmp_path: Path) -> None:
        """A type parameter in a file that starts with a UTF-8 byte order mark keeps its underscore."""
        source = "\ufeffdef f[_T](x: _T): ...\n"
        file = tmp_path / "x.py"
        file.write_text(source)
        recipe = PrivateTypeParameterCheck(file)
        recipe.run()
        assert_that(file.read_text(), equal_to(source))
        assert_that(recipe.outcomes, equal_to([_kept("_T", UnsafeReason.FILE_HAS_BYTE_ORDER_MARK)]))

    @pytest.mark.parametrize(
        ("source", "outcomes"),
        [
            pytest.param(
                "def f[_T, **_P, *_Ts](x: _T) -> _T: ...\n",
                [
                    Outcome("_T", changed=True, kind="TypeVar"),
                    Outcome("_P", changed=True, kind="ParamSpec"),
                    Outcome("_Ts", changed=True, kind="TypeVarTuple"),
                ],
                id="each_kind",
            ),
            pytest.param(
                f"{CAPTURED_OUTER_NAME}\n\ndef g[_T](x: _T) -> _T: ...\n",
                [_kept("_T", NOT_FREE), Outcome("_T", changed=True, kind="TypeVar")],
                id="kept_in_one_definition_renamed_in_another",
            ),
        ],
    )
    def test_outcomes_list_each_private_type_parameter(self, tmp_path: Path, source: str, outcomes: list[Outcome]) -> None:
        """Each private type parameter of each definition is one outcome, with its kind."""
        assert_that(_run_in_memory(source, tmp_path).outcomes, equal_to(outcomes))

    @pytest.mark.parametrize(
        "source",
        [
            pytest.param("def f[_T](x: _T) -> _T:\n    return x\n\nf(1) + ''\n", id="function"),
            pytest.param(
                "class Box[_T]:\n    def __init__(self, item: '_T') -> None:\n        self.item = item\n\nBox(1).item + ''\n",
                id="class_with_string_annotation",
            ),
        ],
    )
    def test_renamed_code_keeps_its_types(self, tmp_path: Path, source: str) -> None:
        """Pyright reports the same errors for the code before and after the recipe."""
        renamed = _run_recipe(source, tmp_path)

        assert_that(renamed, not_(equal_to(source)))
        assert_that(_type_check(renamed, tmp_path), equal_to(_type_check(source, tmp_path)))

    def test_renaming_a_captured_name_would_change_its_types(self, tmp_path: Path) -> None:
        """Renaming `_T` where `T` is read would make that read refer to the type parameter, which pyright reports."""
        renamed_anyway = CAPTURED_OUTER_NAME.replace("_T", "T")

        assert_that(_type_check(renamed_anyway, tmp_path), not_(equal_to(_type_check(CAPTURED_OUTER_NAME, tmp_path))))

    def test_renamed_annotations_resolve_to_the_type_parameters(self, tmp_path: Path) -> None:
        """The renamed module runs, and its annotations, a string one included, evaluate to the renamed type parameter."""
        renamed = _run_recipe('def f[_T](x: _T, y: "list[_T]") -> _T:\n    return x\n', tmp_path)
        (tmp_path / "module.py").write_text(renamed)
        function = runpy.run_path(str(tmp_path / "module.py"))["f"]
        (type_parameter,) = function.__type_params__

        hints = typing.get_type_hints(function)

        assert_that(type_parameter.__name__, equal_to("T"))
        assert_that(hints["x"], same_instance(type_parameter))
        assert_that(hints["y"], equal_to(list[type_parameter]))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param(CAPTURED_OUTER_NAME, 1, id="new_name_read_in_the_definition"),
            pytest.param(PARAMETER_WITH_THE_NEW_NAME, "TypeVar", id="new_name_is_a_parameter"),
            pytest.param(GLOBAL_WITH_THE_NEW_NAME, "TypeVar", id="new_name_is_declared_global"),
        ],
    )
    def test_renaming_to_a_name_in_use_would_change_what_it_returns(self, tmp_path: Path, source: str, expected: object) -> None:
        """Renaming `_T` where `T` is read or bound would make a name refer to something else, so the result changes."""
        (tmp_path / "before.py").write_text(source)
        (tmp_path / "after.py").write_text(source.replace("_T", "T"))

        before = runpy.run_path(str(tmp_path / "before.py"))["f"](0)
        after = runpy.run_path(str(tmp_path / "after.py"))["f"](0)

        assert_that(before, equal_to(expected))
        assert_that(after, not_(equal_to(before)))
