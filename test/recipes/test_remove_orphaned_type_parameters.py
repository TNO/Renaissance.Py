# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for RemoveOrphanedTypeParameters.

Pyright and the interpreter show that a declaration which only a string or another file names cannot be removed.
"""

import json
import runpy
lazy from pathlib import Path

import pyright
import pytest
from hamcrest import assert_that, calling, empty, equal_to, not_, raises

from renaissance.project.python_project import PythonProject
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.remove_orphaned_type_parameters import RemoveOrphanedTypeParameters
from renaissance.recipes.type_parameter_rules import UnsafeReason

IMPORTS = "from typing import Generic, ParamSpec, TypeAlias, TypeVar, TypeVarTuple\n"
DECLARATION = 'T = TypeVar("T")\n'
STRING_TYPE_ALIAS = 'Items: TypeAlias = "list[T]"\n'
EXPORT = '__all__ = ["T"]\n'
IMPORT_BY_ANOTHER_FILE = "from x import T\n"
READ_OUTSIDE_THE_DEFINITION = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="libcst takes a name in a default or decorator of a function for the type parameter of that function.",
)
REMOVED = Outcome("T", changed=True, kind="TypeVar")
REMOVED_U = Outcome("U", changed=True, kind="TypeVar")


def _run(source: str, directory: Path, other_source: str = "") -> RemoveOrphanedTypeParameters:
    """Run the recipe in memory on `x.py` with source, in a project with one other file with other_source; return the recipe."""
    file = directory / "x.py"
    file.write_text(source)
    (directory / "other.py").write_text(other_source)
    recipe = RemoveOrphanedTypeParameters(file)
    recipe.project = PythonProject(directory)
    recipe.in_memory = True
    recipe.run()
    return recipe


def _kept(reason: UnsafeReason) -> Outcome:
    """Return the outcome of a TypeVar `T` that nothing uses, but that stays for reason."""
    return Outcome("T", changed=False, reason=reason, kind="TypeVar")


def _type_errors(source: str, directory: Path) -> list[str]:
    """Return the message of each error that pyright reports for source."""
    (directory / "module.py").write_text(source)
    result = pyright.run("--outputjson", "module.py", capture_output=True, text=True, cwd=directory)
    output = str(result.stdout)
    report = json.loads(output[output.index("{") :])
    return [item["message"] for item in report["generalDiagnostics"] if item["severity"] == "error"]


def _import(names: str, module: str, source: str, directory: Path) -> None:
    """Write source to a new module in directory, and run a file that imports names from it."""
    (directory / f"{module}.py").write_text(source)
    importer = directory / f"import_{module}.py"
    importer.write_text(f"from {module} import {names}\n")
    runpy.run_path(str(importer))


class TestRemoveOrphanedTypeParameters:
    """Tests for RemoveOrphanedTypeParameters.run."""

    @pytest.mark.parametrize(
        "rest",
        [
            pytest.param("x = 1\n", id="unreferenced"),
            pytest.param("def b[T](x: T) -> T:\n    return x\n", id="function-with-its-own-type-parameter"),
            pytest.param("class Box[T]:\n    def get(self, x: T) -> T:\n        return x\n", id="class-with-its-own-type-parameter"),
            pytest.param("def outer():\n    def inner[T](x: T) -> T:\n        return x\n", id="nested-function"),
            pytest.param("def outer[T](x: T) -> T:\n    def inner(y: T) -> T:\n        return y\n    return inner(x)\n", id="closure"),
            pytest.param('def b():\n    """Return a T."""\n', id="named-in-a-docstring"),
            pytest.param("# T was here\nx = 1\n", id="named-in-a-comment"),
            pytest.param('x = "Type"\n', id="part-of-a-word-in-a-string"),
        ],
    )
    def test_removes_a_declaration_that_nothing_uses(self, tmp_path: Path, rest: str) -> None:
        """A declaration is removed when no code uses it, also if a type parameter with the same name is used."""
        recipe = _run(IMPORTS + DECLARATION + rest, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(IMPORTS + rest))
        assert_that(recipe.outcomes, equal_to([REMOVED]))

    @pytest.mark.parametrize(
        ("declaration", "name", "kind"),
        [
            pytest.param('T = TypeVar("T", int, str)\n', "T", "TypeVar", id="constraints"),
            pytest.param('T = TypeVar("T", bound=int, covariant=True)\n', "T", "TypeVar", id="keyword-arguments"),
            pytest.param('T = TypeVar("T", bound=list[int])\n', "T", "TypeVar", id="subscript-in-an-argument"),
            pytest.param('T = TypeVar(\n    "T",\n    bound=int,\n)\n', "T", "TypeVar", id="multi-line"),
            pytest.param('P = ParamSpec("P")\n', "P", "ParamSpec", id="param-spec"),
            pytest.param('Ts = TypeVarTuple("Ts")\n', "Ts", "TypeVarTuple", id="type-var-tuple"),
        ],
    )
    def test_removes_each_kind_of_declaration(self, tmp_path: Path, declaration: str, name: str, kind: str) -> None:
        """A TypeVar, a ParamSpec and a TypeVarTuple are removed, whatever their arguments."""
        recipe = _run(f"{IMPORTS}{declaration}x = 1\n", tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(f"{IMPORTS}x = 1\n"))
        assert_that(recipe.outcomes, equal_to([Outcome(name, changed=True, kind=kind)]))

    @pytest.mark.parametrize(
        ("source", "expected"),
        [
            pytest.param('T = TypeVar("T")  # noqa: PLC0105\nx = 1\n', "x = 1\n", id="comment-after-it"),
            pytest.param(
                '# explains both T and U below\nT = TypeVar("T")\nU = TypeVar("U")\nPair = tuple[U, U]\n',
                '# explains both T and U below\nU = TypeVar("U")\nPair = tuple[U, U]\n',
                id="comment-above-it",
            ),
        ],
    )
    def test_removes_only_the_comment_after_the_declaration(self, tmp_path: Path, source: str, expected: str) -> None:
        """The comment on the line of a removed declaration goes with it; one above it can be about the next line too."""
        assert_that(_run(IMPORTS + source, tmp_path).apply_to_string(), equal_to(IMPORTS + expected))

    @pytest.mark.parametrize(
        "imports",
        [
            pytest.param("from typing_extensions import TypeVar\n", id="typing-extensions"),
            pytest.param(
                "try:\n    from typing import TypeVar\nexcept ImportError:\n    from typing_extensions import TypeVar\n", id="fallback"
            ),
        ],
    )
    def test_removes_a_declaration_with_an_imported_constructor(self, tmp_path: Path, imports: str) -> None:
        """The constructor can come from typing_extensions too, or from either module."""
        assert_that(_run(imports + DECLARATION, tmp_path).apply_to_string(), equal_to(imports))

    @pytest.mark.parametrize(
        "imports",
        [
            pytest.param("def TypeVar(name): ...\n", id="function-of-the-file"),
            pytest.param("from registry import TypeVar\n", id="another-module"),
            pytest.param("from typing import NewType as TypeVar\n", id="another-name-of-typing"),
            pytest.param("from typing import TypeVar\nTypeVar = print\n", id="assigned-again"),
            pytest.param("from typing import *\n", id="star-import"),
        ],
    )
    def test_keeps_a_declaration_with_an_unknown_constructor(self, tmp_path: Path, imports: str) -> None:
        """A call of something else that is named TypeVar can do anything, so it stays."""
        recipe = _run(imports + DECLARATION, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(imports + DECLARATION))
        assert_that(recipe.outcomes, equal_to([_kept(UnsafeReason.CONSTRUCTOR_NOT_FROM_TYPING)]))

    @pytest.mark.parametrize(
        "rest",
        [
            pytest.param("def b(x: T) -> T:\n    return x\n", id="annotation"),
            pytest.param("def a[T](x: T) -> T:\n    return x\ndef b(x: T) -> T:\n    return x\n", id="only-one-function-converted"),
            pytest.param('def b(x: "T") -> None: ...\n', id="string-annotation"),
            pytest.param('def b(x: "list[T]") -> None: ...\n', id="inside-a-string-annotation"),
            pytest.param("class Box(Generic[T]): ...\n", id="generic-base"),
            pytest.param("def b[T](x=T): ...\n", id="default-of-a-converted-function", marks=READ_OUTSIDE_THE_DEFINITION),
            pytest.param("@d(T)\ndef b[T](): ...\n", id="decorator-of-a-converted-function", marks=READ_OUTSIDE_THE_DEFINITION),
        ],
    )
    def test_keeps_a_declaration_that_is_used(self, tmp_path: Path, rest: str) -> None:
        """A declaration that is still used stays, without an outcome."""
        source = IMPORTS + DECLARATION + rest
        recipe = _run(source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, empty())

    @pytest.mark.parametrize(
        ("source", "other_source", "reason"),
        [
            pytest.param(DECLARATION + EXPORT, "", UnsafeReason.EXPORTED_WITH_ALL, id="exported"),
            pytest.param(DECLARATION + '__all__.append("T")\n', "", UnsafeReason.EXPORTED_WITH_ALL, id="appended-to-exports"),
            pytest.param(DECLARATION + STRING_TYPE_ALIAS, "", UnsafeReason.MAYBE_USED_IN_STRING, id="string-type-alias"),
            pytest.param(
                DECLARATION + '__all__ = ["Items"]\n' + STRING_TYPE_ALIAS,
                "",
                UnsafeReason.MAYBE_USED_IN_STRING,
                id="string-next-to-exports",
            ),
            pytest.param(DECLARATION, IMPORT_BY_ANOTHER_FILE, UnsafeReason.MAYBE_USED_IN_OTHER_FILE, id="imported-by-another-file"),
            pytest.param('T = TypeVar("T", bound=register())\n', "", UnsafeReason.ARGUMENT_RUNS_CODE, id="call-in-a-keyword-argument"),
            pytest.param('T = TypeVar("T", *TYPES)\n', "", UnsafeReason.ARGUMENT_RUNS_CODE, id="unpacked-arguments"),
            pytest.param('T = TypeVar("T", **OPTIONS)\n', "", UnsafeReason.ARGUMENT_RUNS_CODE, id="unpacked-keyword-arguments"),
            pytest.param('T = TypeVar("T", bound=(Bound := int))\n', "", UnsafeReason.ARGUMENT_RUNS_CODE, id="name-bound-in-an-argument"),
            pytest.param('T = TypeVar("T"); x = 1\n', "", UnsafeReason.OTHER_CODE_ON_SAME_LINE, id="before-another-statement"),
            pytest.param('x = 1; T = TypeVar("T")\n', "", UnsafeReason.OTHER_CODE_ON_SAME_LINE, id="after-another-statement"),
        ],
    )
    def test_keeps_a_declaration_that_is_not_safe_to_remove(
        self, tmp_path: Path, source: str, other_source: str, reason: UnsafeReason
    ) -> None:
        """A declaration that nothing seems to use stays when removing it can break code, and its outcome tells why."""
        recipe = _run(IMPORTS + source, tmp_path, other_source)
        assert_that(recipe.apply_to_string(), equal_to(IMPORTS + source))
        assert_that(recipe.outcomes, equal_to([_kept(reason)]))

    def test_keeps_an_unused_declaration_without_a_project(self, tmp_path: Path) -> None:
        """A declaration stays when the recipe does not know the project, as another file can use it."""
        file = tmp_path / "x.py"
        file.write_text(IMPORTS + DECLARATION)
        recipe = RemoveOrphanedTypeParameters(file)
        recipe.run()
        assert_that(file.read_text(), equal_to(IMPORTS + DECLARATION))
        assert_that(recipe.outcomes, equal_to([_kept(UnsafeReason.NO_PROJECT_GIVEN)]))

    @pytest.mark.parametrize("target", ["config.T", 'types["T"]'])
    def test_ignores_a_type_parameter_that_has_no_name_of_its_own(self, tmp_path: Path, target: str) -> None:
        """A TypeVar assigned to an attribute or an item stays, without an outcome."""
        source = f'{IMPORTS}{target} = TypeVar("T")\n'
        recipe = _run(source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(source))
        assert_that(recipe.outcomes, empty())

    def test_leaves_a_file_with_a_byte_order_mark_unchanged(self, tmp_path: Path) -> None:
        """A declaration in a file that starts with a UTF-8 byte order mark stays."""
        file = tmp_path / "x.py"
        file.write_text(f"\ufeff{IMPORTS}{DECLARATION}")
        recipe = RemoveOrphanedTypeParameters(file)
        recipe.project = PythonProject(tmp_path)
        recipe.run()
        assert_that(file.read_text(), equal_to(f"\ufeff{IMPORTS}{DECLARATION}"))
        assert_that(recipe.outcomes, equal_to([_kept(UnsafeReason.FILE_HAS_BYTE_ORDER_MARK)]))

    def test_keeps_an_exported_name_that_ends_in_a_combining_mark(self, tmp_path: Path) -> None:
        """A name whose last character is not a letter is found in `__all__` too."""
        source = 'x\u0301 = TypeVar("x\u0301")\n__all__ = ["x\u0301"]\n'
        assert_that(_run(IMPORTS + source, tmp_path).apply_to_string(), equal_to(IMPORTS + source))

    def test_decides_about_each_declaration_apart(self, tmp_path: Path) -> None:
        """One unused declaration is removed, while a used one and one that is not safe to remove stay."""
        source = 'T = TypeVar("T")\nU = TypeVar("U")\nP = ParamSpec("P")\n__all__ = ["P"]\nPair = tuple[U, U]\n'
        recipe = _run(IMPORTS + source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(IMPORTS + source.removeprefix(DECLARATION)))
        assert_that(
            recipe.outcomes, equal_to([REMOVED, Outcome("P", changed=False, reason=UnsafeReason.EXPORTED_WITH_ALL, kind="ParamSpec")])
        )

    @pytest.mark.parametrize(
        ("source", "expected", "outcomes"),
        [
            pytest.param(f'{DECLARATION}U = TypeVar("U", default=T)\n', "", [REMOVED_U, REMOVED], id="two"),
            pytest.param(f'{DECLARATION}U = TypeVar("U", default="T")\n', "", [REMOVED_U, REMOVED], id="default-in-a-string"),
            pytest.param(
                f'{DECLARATION}U = TypeVar("U", default=T)\nV = TypeVar("V", default=U)\n',
                "",
                [Outcome("V", changed=True, kind="TypeVar"), REMOVED_U, REMOVED],
                id="three",
            ),
            pytest.param(
                f'{DECLARATION}{EXPORT}U = TypeVar("U", default=T)\n',
                DECLARATION + EXPORT,
                [REMOVED_U, Outcome("T", changed=False, reason=UnsafeReason.EXPORTED_WITH_ALL, kind="TypeVar")],
                id="last-one-is-exported",
            ),
        ],
    )
    def test_removes_a_declaration_that_only_a_removed_one_uses(
        self, tmp_path: Path, source: str, expected: str, outcomes: list[Outcome]
    ) -> None:
        """One run also removes what is unused only without the declarations that it removes, where that is safe."""
        recipe = _run(IMPORTS + source, tmp_path)
        assert_that(recipe.apply_to_string(), equal_to(IMPORTS + expected))
        assert_that(recipe.outcomes, equal_to(outcomes))


class TestNameInAString:
    """Tests that code which names a type parameter only in a string works after the recipe, but not without the declaration."""

    def test_a_string_type_alias_keeps_its_type(self, tmp_path: Path) -> None:
        """Pyright accepts a string type alias after the recipe, and reports an error when its declaration is removed."""
        after_recipe = _run(IMPORTS + DECLARATION + STRING_TYPE_ALIAS, tmp_path).apply_to_string()
        assert_that(_type_errors(after_recipe, tmp_path), empty())
        assert_that(_type_errors(IMPORTS + STRING_TYPE_ALIAS, tmp_path), not_(empty()))

    def test_an_exported_name_can_be_imported(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A star import of a file that exports the name works after the recipe, and fails when its declaration is removed."""
        monkeypatch.syspath_prepend(tmp_path)
        _import("*", "exported_after_recipe", _run(IMPORTS + DECLARATION + EXPORT, tmp_path).apply_to_string(), tmp_path)
        without_declaration = calling(_import).with_args("*", "exported_without_declaration", IMPORTS + EXPORT, tmp_path)
        assert_that(without_declaration, raises(AttributeError, "T"))


class TestNameInAnotherFile:
    """Tests that a file which imports a type parameter works after the recipe, but not without the declaration."""

    def test_an_imported_name_can_be_imported(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """An import of the name by another file works after the recipe, and fails when its declaration is removed."""
        monkeypatch.syspath_prepend(tmp_path)
        after_recipe = _run(IMPORTS + DECLARATION, tmp_path, IMPORT_BY_ANOTHER_FILE).apply_to_string()
        _import("T", "imported_after_recipe", after_recipe, tmp_path)
        without_declaration = calling(_import).with_args("T", "imported_without_declaration", IMPORTS, tmp_path)
        assert_that(without_declaration, raises(ImportError, "T"))
