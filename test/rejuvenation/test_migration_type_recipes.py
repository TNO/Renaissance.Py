# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the command that runs all typing recipes on a project."""

lazy from pathlib import Path

import pytest
from hamcrest import all_of, assert_that, contains_string, equal_to, not_

from rejuvenation.migration_type_recipes import main
from renaissance.recipes.private_type_parameter_check import PrivateTypeParameterCheck
from renaissance.utils.ruff_utils import RuffCleanup

OLD_FUNCTION = 'from typing import TypeVar\n\n_T = TypeVar("_T")\n\n\ndef first(items: list[_T]) -> _T:\n    return items[0]\n'
NEW_FUNCTION = "def first[T](items: list[T]) -> T:\n    return items[0]\n"
TYPE_VAR_IMPORT = "from typing import TypeVar\n"
CONVERTED_FUNCTION = f'{TYPE_VAR_IMPORT}\n_T = TypeVar("_T")\n\n\n{NEW_FUNCTION}'
INVALID_RUFF_SETTINGS = "no-such-setting = 1\n"
DECLARATION = f'{TYPE_VAR_IMPORT}\nT = TypeVar("T")\n'
DEFAULT = (
    'from typing_extensions import TypeVar\n\nT = TypeVar("T", default=int)\n\n\ndef first(items: list[T]) -> T:\n    return items[0]\n'
)
NEW_DEFAULT = "def first[T = int](items: list[T]) -> T:\n    return items[0]\n"
GUARDED_IMPORT = (
    "from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from os import PathLike\n\n\ndef f(path: PathLike) -> None: ...\n"
)
LAZY_IMPORT = "lazy from os import PathLike\n\n\ndef f(path: PathLike) -> None: ...\n"
METHOD = (
    'from typing import TypeVar\n\nT = TypeVar("T", bound="Shape")\n\n\nclass Shape:\n    def copy(self: T) -> T:\n        return self\n'
)
METHOD_WITHOUT_SELF = 'class Shape:\n    def copy[T: "Shape"](self: T) -> T:\n        return self\n'
ADJACENT_T_STRINGS = pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason='libcst cannot parse `t"a" t"b"`, see https://github.com/Instagram/LibCST/issues/1485.',
)
COMMENTED_GUARD = "if (\n    # Only for type checkers.\n    False\n):\n    import os\n\nprint(os)\n"
INVALID = "from typing import ParamSpec\n\nprint 'x'\n"
SHAPES = """from typing import Generic, TypeVar, overload

T = TypeVar("T")
_S = TypeVar("_S")


class Box(Generic[T]):
    def get(self) -> T: ...


@overload
def first(items: list[_S]) -> _S: ...
@overload
def first(items: set[_S]) -> _S: ...
def first(items): ...
"""
COMMIT_MESSAGE = """Modernise the type hints for Python 3.12 and later.

- Use type parameters in 2 functions.
- Remove 1 unused type parameter declaration.
- Rename 2 private type parameters.

Made with https://github.com/TNO/Renaissance.Py
"""
REPORT = f"""# Renaissance migration report

Files checked: 2, changed: 1, failed: 1.

## Commit message

```text
{COMMIT_MESSAGE}```

## Changed

### `pep695`

- `package/shapes.py`: `first` (2)

### `orphans`

- `package/shapes.py`: `_S`

### `private-names`

- `package/shapes.py`: `_S` (2)

## Left unchanged

### `pep695`

- class is generic
  - `package/shapes.py`: `get`

## Failed

- `package/broken.py`: ParserSyntaxError: Syntax Error @ 3:7.
"""
REPORT_WITHOUT_CHANGES = """# Renaissance migration report

Files checked: 1, changed: 0, failed: 0.
"""


def _write(directory: Path, name: str, source: str) -> Path:
    """Write source to the file name in directory, and return the file."""
    file = directory / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(source)
    return file


class TestMain:
    """Tests for main."""

    @pytest.mark.parametrize(
        ("version", "source", "expected"),
        [
            pytest.param("3.12", OLD_FUNCTION, NEW_FUNCTION, id="all-type-parameter-recipes"),
            pytest.param("3.12", NEW_FUNCTION, NEW_FUNCTION, id="nothing-to-do"),
            pytest.param("3.12", DEFAULT, DEFAULT, id="default-before-3.13"),
            pytest.param("3.13", DEFAULT, NEW_DEFAULT, id="default-from-3.13"),
            pytest.param(
                "3.14", f'{OLD_FUNCTION}\n\nx = t"a" t"b"\n', f'{NEW_FUNCTION}\n\nx = t"ab"\n', marks=ADJACENT_T_STRINGS, id="t-strings"
            ),
            pytest.param("3.12", "def f\u0301[_T](x: _T): ...\n", "def f\u0301[T](x: T): ...\n", id="combining-mark-in-a-name"),
            pytest.param("3.14", GUARDED_IMPORT, GUARDED_IMPORT, id="guarded-import-before-3.15"),
            pytest.param("3.15", GUARDED_IMPORT, LAZY_IMPORT, id="guarded-import-from-3.15"),
            pytest.param("3.15", COMMENTED_GUARD, "lazy import os\n\nprint(os)\n", id="comment-before-the-condition"),
        ],
    )
    def test_modernises_for_the_oldest_supported_version(self, tmp_path: Path, version: str, source: str, expected: str) -> None:
        """The recipes run one after another, use only what the given Python version supports, and leave no unused imports."""
        file = _write(tmp_path, "module.py", source)
        assert_that(main([str(tmp_path), "--py", version]), equal_to(0))
        assert_that(file.read_text(), equal_to(expected))

    @pytest.mark.parametrize(
        ("marker", "path"),
        [
            pytest.param("package/pyproject.toml", "package", id="directory"),
            pytest.param("package/pyproject.toml", "package/types.py", id="file"),
            pytest.param("pyproject.toml", "package", id="directory-without-repository"),
        ],
    )
    def test_keeps_what_the_rest_of_the_project_uses(self, tmp_path: Path, marker: str, path: str) -> None:
        """A declaration stays if a file outside the given path imports it, and that file is not changed."""
        if marker != "pyproject.toml":
            (tmp_path / ".git").mkdir()
        _write(tmp_path, marker, "")
        types = _write(tmp_path, "package/types.py", DECLARATION)
        other_source = f"from package.types import T\n\n{OLD_FUNCTION}"
        other = _write(tmp_path, "tests/other.py", other_source)
        assert_that(main([str(tmp_path / path), "--py", "3.12"]), equal_to(0))
        assert_that(types.read_text(), equal_to(DECLARATION))
        assert_that(other.read_text(), equal_to(other_source))

    def test_continues_after_a_file_that_fails(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """A file that cannot be parsed is reported once and stays as it was; the other files are modernised."""
        invalid = _write(tmp_path, "a.py", INVALID)
        valid = _write(tmp_path, "b.py", OLD_FUNCTION)
        assert_that(main([str(tmp_path), "--py", "3.12"]), equal_to(3))
        assert_that(invalid.read_text(), equal_to(INVALID))
        assert_that(valid.read_text(), equal_to(NEW_FUNCTION))
        output = capsys.readouterr().out
        assert_that(output.count("a.py failed"), equal_to(1))
        assert_that(output, all_of(contains_string("b.py changed"), not_(contains_string("a.py changed"))))

    def test_undoes_the_recipe_that_fails(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """A file that a recipe already wrote when it failed gets the content from before that recipe back."""

        def fail(recipe: PrivateTypeParameterCheck) -> None:
            """Write invalid code to the file of recipe, and fail."""
            Path(recipe.filename).write_text(INVALID)
            message = "invalid code"
            raise ValueError(message)

        monkeypatch.setattr(PrivateTypeParameterCheck, "run", fail)
        file = _write(tmp_path, "module.py", OLD_FUNCTION)
        assert_that(main([str(tmp_path), "--py", "3.12"]), equal_to(3))
        assert_that(file.read_text(), equal_to(NEW_FUNCTION.replace("T", "_T")))

    def test_continues_after_a_file_that_it_cannot_write(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """A read-only file is reported as failed, and the other files are modernised."""
        read_only = _write(tmp_path, "a.py", OLD_FUNCTION)
        read_only.chmod(0o444)
        valid = _write(tmp_path, "b.py", OLD_FUNCTION)
        assert_that(main([str(tmp_path), "--py", "3.12"]), equal_to(3))
        assert_that(read_only.read_text(), equal_to(OLD_FUNCTION))
        assert_that(valid.read_text(), equal_to(NEW_FUNCTION))
        assert_that(capsys.readouterr().out, contains_string("a.py failed: PermissionError"))

    def test_reports_that_ruff_failed(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        """When ruff fails after the recipes ran, the report still tells what they changed."""

        def fail(_cleanup: RuffCleanup, _files: list[Path]) -> None:
            """Fail like ruff on a full disk."""
            message = "ruff failed: no space left"
            raise RuntimeError(message)

        monkeypatch.setattr(RuffCleanup, "format", fail)
        _write(tmp_path, "module.py", OLD_FUNCTION)
        report = tmp_path / "report.md"
        assert_that(main([str(tmp_path), "--py", "3.12", "--report", str(report)]), equal_to(3))
        assert_that(report.read_text(), contains_string("- `module.py`: `first`\n"))
        assert_that(report.read_text(), contains_string("## Failed\n\n- RuntimeError: ruff failed: no space left\n"))
        assert_that(capsys.readouterr().out, contains_string("ruff failed: no space left"))

    def test_leaves_the_target_of_a_link_outside_the_path_unchanged(self, tmp_path: Path) -> None:
        """A link to a file outside the given directory is skipped, and one to a file inside it adds nothing."""
        outside = _write(tmp_path, "outside.py", OLD_FUNCTION)
        inside = _write(tmp_path, "project/module.py", OLD_FUNCTION)
        try:
            (tmp_path / "project/link.py").symlink_to(outside)
            (tmp_path / "project/another_link.py").symlink_to(inside)
        except OSError:
            pytest.skip("this user cannot make symbolic links")
        report = tmp_path / "report.md"
        assert_that(main([str(tmp_path / "project"), "--py", "3.12", "--report", str(report)]), equal_to(0))
        assert_that(outside.read_text(), equal_to(OLD_FUNCTION))
        assert_that(inside.read_text(), equal_to(NEW_FUNCTION))
        assert_that(report.read_text(), contains_string("Files checked: 1, changed: 1, failed: 0."))

    @pytest.mark.parametrize(
        ("options", "source", "expected"),
        [
            pytest.param("--select pep695", OLD_FUNCTION, OLD_FUNCTION.replace("first(", "first[_T]("), id="one-rule"),
            pytest.param("--select pep695,private-names", OLD_FUNCTION, CONVERTED_FUNCTION, id="two-rules"),
            pytest.param("--select pep695 --select private-names", OLD_FUNCTION, CONVERTED_FUNCTION, id="repeated-option"),
            pytest.param("--select pep695,orphans,private-names --ignore orphans", OLD_FUNCTION, CONVERTED_FUNCTION, id="both-options"),
            pytest.param("--ignore self-type", METHOD, METHOD_WITHOUT_SELF, id="without-self-type"),
            pytest.param("--ignore private-names", OLD_FUNCTION, NEW_FUNCTION.replace("T", "_T"), id="without-private-names"),
            pytest.param("--ignore ruff-imports", OLD_FUNCTION, f"{TYPE_VAR_IMPORT}\n\n{NEW_FUNCTION}", id="without-ruff-imports"),
            pytest.param("--ignore ruff-format", OLD_FUNCTION, f"\n\n\n{NEW_FUNCTION}", id="without-ruff-format"),
            pytest.param("--py 3.15 --ignore lazy-imports", GUARDED_IMPORT, GUARDED_IMPORT, id="without-lazy-imports"),
        ],
    )
    def test_runs_the_chosen_rules(self, tmp_path: Path, options: str, source: str, expected: str) -> None:
        """The rules of --select run, or all rules without it, except those of --ignore."""
        file = _write(tmp_path, "module.py", source)
        assert_that(main([str(tmp_path), "--py", "3.12", *options.split()]), equal_to(0))
        assert_that(file.read_text(), equal_to(expected))

    def test_runs_without_ruff_rules_when_ruff_cannot_run(self, tmp_path: Path) -> None:
        """A project with settings that ruff rejects can still be modernised, without the rules that need ruff."""
        _write(tmp_path, "ruff.toml", INVALID_RUFF_SETTINGS)
        file = _write(tmp_path, "module.py", OLD_FUNCTION)
        assert_that(main([str(tmp_path), "--py", "3.12", "--ignore", "ruff-imports,ruff-format"]), equal_to(0))
        assert_that(file.read_text(), contains_string(NEW_FUNCTION))

    @pytest.mark.parametrize(
        "excluded",
        [
            pytest.param("package/old.py", id="file"),
            pytest.param("package", id="directory"),
            pytest.param("empty.py,package", id="two-paths"),
        ],
    )
    def test_leaves_excluded_files_unchanged(self, tmp_path: Path, excluded: str) -> None:
        """A file that --exclude names, or that is in a directory it names, stays as it was, and so does what it imports."""
        old_source = f"from types_of_project import T\n\n{OLD_FUNCTION}"
        old = _write(tmp_path, "package/old.py", old_source)
        types = _write(tmp_path, "types_of_project.py", DECLARATION)
        other = _write(tmp_path, "package_other.py", OLD_FUNCTION)
        _write(tmp_path, "empty.py", "")
        assert_that(main([str(tmp_path), "--py", "3.12", "--exclude", excluded]), equal_to(0))
        assert_that(old.read_text(), equal_to(old_source))
        assert_that(types.read_text(), equal_to(DECLARATION))
        assert_that(other.read_text(), equal_to(NEW_FUNCTION))

    def test_reports_what_happened(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """The report has what each rule changed, what it left with the reason, and what failed; the commit message is printed."""
        _write(tmp_path, "package/broken.py", INVALID)
        _write(tmp_path, "package/shapes.py", SHAPES)
        report = tmp_path / "report.md"
        assert_that(main([str(tmp_path), "--py", "3.12", "--report", str(report)]), equal_to(3))
        assert_that(report.read_text(), equal_to(REPORT))
        assert_that(capsys.readouterr().out, contains_string(COMMIT_MESSAGE))

    def test_reports_that_nothing_changed(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """Without a change there is no commit message, and the report has only the number of files."""
        _write(tmp_path, "module.py", NEW_FUNCTION)
        report = tmp_path / "report.md"
        assert_that(main([str(tmp_path), "--py", "3.12", "--report", str(report)]), equal_to(0))
        assert_that(report.read_text(), equal_to(REPORT_WITHOUT_CHANGES))
        assert_that(capsys.readouterr().out, not_(contains_string("Modernise the type hints")))

    @pytest.mark.parametrize(
        ("version", "source", "change"),
        [
            pytest.param("3.12", METHOD, "- Use Self in 1 method.\n", id="self-type"),
            pytest.param("3.15", GUARDED_IMPORT, "- Make 1 import lazy.\n", id="lazy-imports"),
        ],
    )
    def test_commit_message_names_the_change(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], version: str, source: str, change: str
    ) -> None:
        """The commit message says what a rule did."""
        _write(tmp_path, "module.py", source)
        main([str(tmp_path), "--py", version])
        assert_that(capsys.readouterr().out, contains_string(change))

    @pytest.mark.parametrize(
        ("options", "message"),
        [
            pytest.param("--select pep-695", "unknown rule 'pep-695'", id="unknown-rule"),
            pytest.param("--select lazy-imports", "lazy-imports needs --py 3.15 or higher", id="rule-for-newer-python"),
            pytest.param("--exclude missing.py", "no such file or directory: missing.py", id="missing-path"),
            pytest.param("--report module.py", "not a Markdown file in an existing directory: module.py", id="report-in-python-file"),
            pytest.param("--report missing/report.md", "in an existing directory: missing", id="report-in-missing-directory"),
        ],
    )
    def test_rejects_impossible_choices(self, tmp_path: Path, capsys: pytest.CaptureFixture[str], options: str, message: str) -> None:
        """A rule that does not exist or cannot run, or a path that cannot be used, is a usage error, and nothing changes."""
        file = _write(tmp_path, "module.py", OLD_FUNCTION)
        with pytest.raises(SystemExit, match=r"^2$"):
            main([str(tmp_path), "--py", "3.14", *options.split()])
        assert_that(capsys.readouterr().err, contains_string(message))
        assert_that(file.read_text(), equal_to(OLD_FUNCTION))

    @pytest.mark.parametrize(
        ("path", "version", "message"),
        [
            pytest.param("missing", "3.12", "not a directory or a Python file", id="missing-path"),
            pytest.param("ruff.toml", "3.12", "not a directory or a Python file", id="other-file"),
            pytest.param(".", "3.11", "expected 3.12 or higher", id="old-version"),
            pytest.param(".", "3", "expected 3.12 or higher", id="no-minor-version"),
            pytest.param(".", "3.12", "ruff failed", id="invalid-ruff-settings"),
        ],
    )
    def test_rejects_wrong_arguments(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str], path: str, version: str, message: str
    ) -> None:
        """A path, version or project that the command cannot use is a usage error, and nothing changes."""
        _write(tmp_path, "ruff.toml", INVALID_RUFF_SETTINGS)
        file = _write(tmp_path, "module.py", OLD_FUNCTION)
        with pytest.raises(SystemExit, match=r"^2$"):
            main([str(tmp_path / path), "--py", version])
        assert_that(capsys.readouterr().err, contains_string(message))
        assert_that(file.read_text(), equal_to(OLD_FUNCTION))
