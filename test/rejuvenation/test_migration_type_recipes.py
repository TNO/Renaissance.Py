# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the migration_type_recipes.py CLI script (src/rejuvenation)."""

import ast
import codecs
import importlib
import re
import sys
import textwrap
from contextlib import contextmanager
from unittest.mock import patch
lazy from collections.abc import Generator
lazy from pathlib import Path

import libcst as cst
import pytest
from hamcrest import assert_that, contains_string, equal_to, matches_regexp, none, not_, not_none, same_instance
lazy from pytest_mock import MockerFixture

from rejuvenation import migration_type_recipes as migration
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.type_checking_to_lazy import TypeCheckingToLazy
from renaissance.recipes.type_parameter_rules import DOCS_BASE_URL, UNSAFE_RULES, UnsafeReason

LEGACY_TYPEVAR_SOURCE = textwrap.dedent("""\
    from typing import TypeVar

    T = TypeVar("T")


    def identity(x: T) -> T:
        return x
    """)

UNSAFE_TYPEVAR_SOURCE = textwrap.dedent("""\
    from typing import TypeVar

    T = TypeVar("T")

    __all__ = ["T"]


    def identity(x: T) -> T:
        return x
    """)

_NO_RUFF = ("--ignore", "ruff-imports,ruff-format")
_TYPEVAR_IMPORT = "from typing import TypeVar"

_SELF_METHOD = "class Shape:\n    def copy{brackets}(self{annotation}) -> {returns}:\n        return self\n"
_SELF_TYPEVAR_METHOD = _SELF_METHOD.format(brackets="", annotation=": T", returns="T")
_SELF_CONVERTED = _SELF_METHOD.format(brackets="", annotation="", returns="Self")

# Renaming `_T` would make `return T` return the type parameter instead of the module-level `T`.
_REFUSED_RENAME_SOURCE = "T = 1\n\n\ndef outer[_T](x: _T) -> _T:\n    return T\n"
_STRING_REFUSED_FUNCTION = 'def joined[_T](x: "list[" "_T]") -> _T: ...\n'
_RENAMEABLE_FUNCTION = "\n\ndef identity[_T](x: _T) -> _T:\n    return x\n"
_RENAMED_FUNCTION = "\n\ndef identity[T](x: T) -> T:\n    return x\n"


def _review_entry(reason: UnsafeReason) -> str:
    """Return the NEEDS MANUAL REVIEW entry that lists `_T` of `mod.py` under reason."""
    message = UNSAFE_RULES[reason].message
    return f"**{message[:1].upper()}{message[1:]}**\n  `mod.py`: `_T`\n"


_NEW_NAME_NOT_FREE_ENTRY = _review_entry(UnsafeReason.NEW_NAME_NOT_FREE)
_USE_NOT_RENAMEABLE_ENTRY = _review_entry(UnsafeReason.USE_NOT_RENAMEABLE)


def _report_of(tmp_path: Path, *args: str) -> str:
    """Run main() with args and --report, and return the Markdown report it wrote."""
    report = tmp_path / "report.md"
    migration.main([*args, "--report", str(report)])
    return report.read_text()


class TestProcessFile:
    """process_file: writes changes for real, and isolates per-file errors."""

    def test_converts_function_but_keeps_a_declaration_imported_elsewhere(self, tmp_path: Path) -> None:
        """The function is converted on disk, the declaration stays, and the report says why it stayed."""
        target = tmp_path / "mod.py"
        target.write_text(LEGACY_TYPEVAR_SOURCE)

        report = migration.process_file(target, min_python=(3, 12), project_root=tmp_path, project_wide_imported_names=frozenset({"T"}))

        assert_that(migration.has_fixed(report), equal_to(obj=True))
        reasons = report.reasons or {}
        assert_that(reasons.get("orphaned"), equal_to({"T": UnsafeReason.IMPORTED_ELSEWHERE_IN_PROJECT}))
        written = target.read_text()
        assert_that(written, contains_string("def identity[T](x: T) -> T:"))
        assert_that(written, contains_string('T = TypeVar("T")'))

    @pytest.mark.parametrize(
        ("source", "parses"),
        [
            pytest.param("x = 1\n", 1, id="nothing-to-change"),
            pytest.param(LEGACY_TYPEVAR_SOURCE, 3, id="converted"),
        ],
    )
    def test_parses_the_file_with_libcst_once_and_after_each_commit(
        self, tmp_path: Path, mocker: MockerFixture, source: str, parses: int
    ) -> None:
        """The type parameter recipes share one libcst parse of the file, which a recipe only renews when it commits a change."""
        target = tmp_path / "mod.py"
        target.write_text(source)
        load = mocker.spy(PythonCstNode, "load")

        migration.process_file(target, min_python=(3, 12), project_root=tmp_path, project_wide_imported_names=frozenset[str]())

        assert_that(load.call_count, equal_to(parses))

    def test_syntax_error_reported_as_error_not_raised(self, tmp_path: Path) -> None:
        """A file that fails to parse is reported on FileReport.error, not raised."""
        target = tmp_path / "broken.py"
        target.write_text("def broken(:\n")

        report = migration.process_file(target, min_python=(3, 12), project_root=tmp_path, project_wide_imported_names=frozenset[str]())

        assert_that(report.error, not_none())
        assert_that(report.result, none())


class TestRuffCleanup:
    """main(): the final ruff pass cleans up the imports and type parameter names of the modified files."""

    @pytest.mark.parametrize(
        ("extra_args", "imports", "numbers"),
        [
            pytest.param([], [], "NUMBERS = [1, 2]", id="default-cleans-and-formats"),
            pytest.param(["--ignore", "ruff-imports"], [_TYPEVAR_IMPORT], "NUMBERS = [1, 2]", id="ignore-ruff-imports-keeps-import"),
            pytest.param(["--ignore", "ruff-format"], [], "NUMBERS = [1,2]", id="ignore-ruff-format-keeps-layout"),
            pytest.param(list(_NO_RUFF), [_TYPEVAR_IMPORT], "NUMBERS = [1,2]", id="ignore-both-keeps-import-and-layout"),
        ],
    )
    def test_unused_typevar_import_cleanup_and_format(
        self,
        tmp_path: Path,
        extra_args: list[str],
        imports: list[str],
        numbers: str,
    ) -> None:
        """ruff-imports drops the redundant TypeVar import and ruff-format formats the file; conversion runs either way."""
        target = tmp_path / "mod.py"
        target.write_text(LEGACY_TYPEVAR_SOURCE + "\n\nNUMBERS = [1,2]\n")

        exit_code = migration.main([str(target), "--py", "3.12", *extra_args])

        assert_that(exit_code, equal_to(0))
        written = target.read_text()
        assert_that(written, contains_string("def identity[T]"))
        assert_that([line for line in written.splitlines() if "import" in line], equal_to(imports))
        assert_that(written, contains_string(numbers))

    @pytest.mark.parametrize(
        ("source", "signature"),
        [
            pytest.param(
                textwrap.dedent("""\
                    from __future__ import annotations

                    from typing import Generic, TypeVar

                    _T = TypeVar("_T")


                    def first(items: list[_T]) -> _T:
                        return items[0]


                    class Box(Generic[_T]):
                        pass
                    """),
                "def first[T](items: list[T]) -> T:",
                id="declaration-kept-by-generic-class",
            ),
        ],
    )
    def test_converted_signature_keeps_its_names(self, tmp_path: Path, source: str, signature: str) -> None:
        """After the ruff pass, a declared type parameter and its uses in the signature have the same name."""
        target = tmp_path / "mod.py"
        target.write_text(source)

        exit_code = migration.main([str(target), "--py", "3.12"])

        assert_that(exit_code, equal_to(0))
        assert_that(target.read_text(), contains_string(signature))

    def test_unmodified_sibling_file_is_left_untouched(self, tmp_path: Path) -> None:
        """A sibling file with no TypeVar usage - and its own genuinely-unused import - survives main() byte-for-byte."""
        (tmp_path / "mod.py").write_text(LEGACY_TYPEVAR_SOURCE)
        sibling = tmp_path / "sibling.py"
        sibling_source = textwrap.dedent("""\
            import os


            def greet() -> str:
                return "hi"
            """)
        sibling.write_text(sibling_source)

        exit_code = migration.main([str(tmp_path), "--py", "3.12"])

        assert_that(exit_code, equal_to(0))
        assert_that(sibling.read_text(), equal_to(sibling_source))


class TestConsoleReportNeedsReviewSection:
    """main(): what the NEEDS MANUAL REVIEW section lists per reason."""

    def test_names_are_listed_per_file_under_their_reason_and_the_documentation_is_linked_once(self, tmp_path: Path) -> None:
        """Each reason is a heading with its files and names below it; the documentation is linked once, without per-name anchors."""
        target = tmp_path / "mod.py"
        target.write_text(UNSAFE_TYPEVAR_SOURCE)

        output = _report_of(tmp_path, str(target), "--py", "3.12")

        assert_that(output.count(DOCS_BASE_URL), equal_to(1))
        assert_that(output, not_(contains_string("#feature-")))
        assert_that(output, contains_string("**Exported via `__all__`**\n  `mod.py`: `T`\n"))
        assert_that(output, not_(contains_string("    orphaned:")))

    def test_files_and_names_sharing_a_reason_are_listed_under_one_heading(self, tmp_path: Path) -> None:
        """A reason is printed once, with every file it applies to, and a file lists all its names on one line."""
        (tmp_path / "one.py").write_text(UNSAFE_TYPEVAR_SOURCE)
        (tmp_path / "two.py").write_text(
            textwrap.dedent("""\
                from typing import TypeVar

                U = TypeVar("U")

                __all__ = ["U"]


                def identity(x: U) -> U:
                    return x
                """),
        )
        (tmp_path / "three.py").write_text(
            textwrap.dedent("""\
                from typing import TypeVar

                A = TypeVar("A")
                B = TypeVar("B")

                __all__ = ["A", "B"]


                def pair(a: A, b: B) -> tuple[A, B]:
                    return a, b
                """),
        )

        output = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF)

        assert_that(output.count("**Exported via `__all__`**"), equal_to(1))
        for line in ["  `one.py`: `T`\n", "  `three.py`: `A`, `B`\n", "  `two.py`: `U`\n"]:
            assert_that(output, contains_string(line))

    def test_name_converted_in_functions_but_still_used_by_a_generic_class_is_in_both_sections(self, tmp_path: Path) -> None:
        """A name converted in some functions that a generic class still uses is listed as modified and as needing review."""
        target = tmp_path / "mod.py"
        target.write_text(
            textwrap.dedent("""\
                from typing import Generic, TypeVar

                T = TypeVar("T")


                def first(items: list[T]) -> T:
                    return items[0]


                class Box(Generic[T]):
                    def get(self, x: T) -> T:
                        return x
                """),
        )

        output = _report_of(tmp_path, str(target), "--py", "3.12", *_NO_RUFF)

        modified, needs_review = output.split("**NEEDS MANUAL REVIEW (")
        assert_that(output, contains_string("1 modified, 1 need manual review"))
        assert_that(modified, contains_string("    `T`: converted to PEP 695 in functions\n"))
        assert_that(needs_review, contains_string("**Only used inside a class that is generic over it**\n  `mod.py`: `T`\n"))


class TestConsoleReportModifiedSection:
    """main(): what the MODIFIED section lists per file."""

    def test_converted_name_is_not_listed_again_as_removed(self, tmp_path: Path) -> None:
        """A converted name is listed once; only declarations removed without a conversion are listed as removed."""
        target = tmp_path / "mod.py"
        target.write_text(
            textwrap.dedent("""\
                from typing import TypeVar

                T = TypeVar("T")
                U = TypeVar("U")


                def f(x: T) -> T:
                    return x


                def g[U](y: U) -> U:
                    return y
                """),
        )

        output = _report_of(tmp_path, str(target), "--py", "3.12", *_NO_RUFF)

        assert_that(output, contains_string("    `T`: converted to PEP 695 in functions\n"))
        assert_that(output, not_(contains_string("    `T`: unused declaration removed")))
        assert_that(output, contains_string("    `U`: unused declaration removed\n"))


class TestSelfType:
    """main(): a TypeVar that annotates self becomes Self, and the report counts the methods."""

    @pytest.mark.parametrize(
        ("source", "expected", "entry", "summary"),
        [
            pytest.param(
                _SELF_METHOD.format(brackets="[S]", annotation=": S", returns="S"),
                f"from typing import Self\n\n\n{_SELF_CONVERTED}",
                "    1 method uses Self\n",
                "Modernize 1 file (Python 3.12+).\n\n- methods that use Self: 1",
                id="type-parameter",
            ),
            pytest.param(
                f'from typing import TypeVar\n\nT = TypeVar("T")\n\n\n{_SELF_TYPEVAR_METHOD}',
                f"from typing import Self\n\n\n{_SELF_CONVERTED}",
                "    `T`: unused declaration removed\n    1 method uses Self\n",
                "Modernize 1 file (Python 3.12+).\n\n- unused declaration removed: T\n- methods that use Self: 1",
                id="typevar-is-not-listed-as-converted",
            ),
            pytest.param(
                f"{LEGACY_TYPEVAR_SOURCE}\n\n{_SELF_TYPEVAR_METHOD}",
                f"from typing import Self\n\n\ndef identity[T](x: T) -> T:\n    return x\n\n\n{_SELF_CONVERTED}",
                "    `T`: converted to PEP 695 in functions\n    1 method uses Self\n",
                "Modernize 1 file (Python 3.12+).\n\n- converted to PEP 695 in functions: T\n- methods that use Self: 1",
                id="typevar-shared-with-a-function",
            ),
        ],
    )
    def test_methods_use_self_and_the_report_counts_them(
        self, tmp_path: Path, source: str, expected: str, entry: str, summary: str
    ) -> None:
        """The methods are converted before PEP 695 is applied, so a TypeVar they no longer use is only removed."""
        target = tmp_path / "mod.py"
        target.write_text(source)

        report = _report_of(tmp_path, str(target), "--py", "3.12")

        assert_that(target.read_text(), equal_to(expected))
        assert_that(report, contains_string("1 modified, 0 need manual review, 0 clean, 0 errors"))
        assert_that(report, contains_string(f"**MODIFIED (1)**\n  `mod.py`\n{entry}"))
        assert_that(report, contains_string(f"**COMMIT MESSAGE**\n\n```text\n{summary}\n```"))

    def test_imported_typevar_becomes_self(self, tmp_path: Path) -> None:
        """A TypeVar of another project file is localized first, so its methods can use Self."""
        (tmp_path / "shapes.py").write_text('from typing import TypeVar\n\nT = TypeVar("T")\n')
        target = tmp_path / "mod.py"
        target.write_text(f"from shapes import T\n\n\n{_SELF_TYPEVAR_METHOD}")

        migration.main([str(tmp_path), "--py", "3.12"])

        assert_that(target.read_text(), equal_to(f"from typing import Self\n\n\n{_SELF_CONVERTED}"))

    def test_methods_are_still_counted_when_the_file_is_processed_again(self, tmp_path: Path) -> None:
        """A second pass, which finds no method to convert, does not hide the methods of the first pass.

        `mod.py` is processed again because `user.py` no longer imports `T` from it once `T` is localized.
        """
        (tmp_path / "mod.py").write_text(f'from typing import TypeVar\n\nT = TypeVar("T")\n\n\n{_SELF_TYPEVAR_METHOD}')
        (tmp_path / "user.py").write_text("from mod import T\n\n\ndef identity(x: T) -> T:\n    return x\n")

        report = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF)

        assert_that(report, contains_string("  `mod.py`\n    `T`: unused declaration removed\n    1 method uses Self\n"))


class TestPrivateTypeParameterRename:
    """main(): a type parameter named with a leading underscore loses it, and the report says what was refused."""

    @pytest.mark.parametrize(
        ("source", "signature", "report_line"),
        [
            pytest.param(
                'from typing import TypeVar\n\n_T = TypeVar("_T")\n\n\ndef identity(x: _T) -> _T:\n    return x\n',
                "def identity[T](x: T) -> T:",
                "    `_T`: converted to PEP 695 in functions, leading underscore removed\n",
                id="converted-then-renamed",
            ),
            pytest.param(
                "def identity[_T](x: _T) -> _T:\n    return x\n",
                "def identity[T](x: T) -> T:",
                "    `_T`: leading underscore removed\n",
                id="already-pep-695",
            ),
        ],
    )
    def test_is_renamed_and_listed_in_the_report_and_the_commit_summary(
        self,
        tmp_path: Path,
        source: str,
        signature: str,
        report_line: str,
    ) -> None:
        """The rename runs by default, after the conversion, and is described next to what else was done to the name."""
        target = tmp_path / "mod.py"
        target.write_text(source)

        output = _report_of(tmp_path, str(target), "--py", "3.12", *_NO_RUFF)

        assert_that(target.read_text(), contains_string(signature))
        assert_that(output, contains_string(report_line))
        assert_that(output, contains_string("- leading underscore removed: _T"))

    def test_refused_rename_leaves_the_file_unchanged_and_is_listed_for_manual_review(self, tmp_path: Path) -> None:
        """A name that keeps its underscore in every definition leaves the file as it is and is listed under NEEDS MANUAL REVIEW."""
        target = tmp_path / "mod.py"
        target.write_text(_REFUSED_RENAME_SOURCE)

        output = _report_of(tmp_path, str(target), "--py", "3.12", *_NO_RUFF)

        assert_that(target.read_text(), equal_to(_REFUSED_RENAME_SOURCE))
        assert_that(output, contains_string("0 modified, 1 need manual review"))
        assert_that(output, contains_string(_NEW_NAME_NOT_FREE_ENTRY))

    def test_name_refused_in_one_function_only_is_listed_as_modified_and_for_manual_review(self, tmp_path: Path) -> None:
        """A name renamed in one function and refused in another is in both sections, as the file did change."""
        target = tmp_path / "mod.py"
        target.write_text(_REFUSED_RENAME_SOURCE + _RENAMEABLE_FUNCTION)

        output = _report_of(tmp_path, str(target), "--py", "3.12", *_NO_RUFF)

        assert_that(target.read_text(), equal_to(_REFUSED_RENAME_SOURCE + _RENAMED_FUNCTION))
        assert_that(output, contains_string("1 modified, 1 need manual review"))
        assert_that(output, contains_string("    `_T`: leading underscore removed\n"))
        assert_that(output, contains_string(_NEW_NAME_NOT_FREE_ENTRY))

    def test_rename_is_still_listed_when_the_file_is_processed_again(self, tmp_path: Path) -> None:
        """A second pass, which only finds the refused `_T`, does not hide the rename of the first pass.

        `mod.py` is processed again because `user.py` no longer imports `T` from it once `T` is localized.
        """
        target = tmp_path / "mod.py"
        target.write_text('from typing import TypeVar\n\nT = TypeVar("T")\n\n\n' + _STRING_REFUSED_FUNCTION + _RENAMEABLE_FUNCTION)
        (tmp_path / "user.py").write_text("from mod import T\n\n\ndef identity(x: T) -> T:\n    return x\n")

        output = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF)

        assert_that(target.read_text(), contains_string(_RENAMED_FUNCTION))
        assert_that(output, contains_string("    `_T`: leading underscore removed\n"))
        assert_that(output, contains_string(_USE_NOT_RENAMEABLE_ENTRY))


def _table_cell(cell: str) -> str:
    """Return cell without its padding, and without its backticks when the whole cell is one code span."""
    text = cell.strip()
    return text[1:-1] if re.fullmatch(r"`[^`]*`", text) else text


def _table_rows(output: str, first_header: str) -> list[list[str]]:
    """Return the data rows, as cells from _table_cell, of the report table whose header starts with first_header."""
    rows = [[_table_cell(cell) for cell in line.strip("|").split("|")] for line in output.splitlines() if line.startswith("|")]
    start = next(index for index, row in enumerate(rows) if row[0] == first_header)
    table: list[list[str]] = []
    for row in rows[start + 2 :]:
        if row[0] in {"Kind", "Reason"}:
            break
        table.append(row)
    return table


class TestSummaryTables:
    """main(): the summary tables at the top of the report."""

    def test_counts_per_kind_and_reasons_by_frequency(self, tmp_path: Path) -> None:
        """A name counts once per file, needs review if it has a reason, errored files are skipped, reasons are ranked."""
        (tmp_path / "fixed.py").write_text(LEGACY_TYPEVAR_SOURCE)
        (tmp_path / "exported_1.py").write_text(UNSAFE_TYPEVAR_SOURCE)
        (tmp_path / "exported_2.py").write_text(UNSAFE_TYPEVAR_SOURCE)
        (tmp_path / "default_paramspec.py").write_text(
            textwrap.dedent("""\
                from collections.abc import Callable
                from typing_extensions import ParamSpec

                P = ParamSpec("P", default=[int])


                def wrap(f: Callable[P, int]) -> Callable[P, int]:
                    return f
                """),
        )
        (tmp_path / "broken.py").write_text("def broken(:\n")

        output = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF)

        assert_that(
            _table_rows(output, "Kind"),
            equal_to([["TypeVar", "3", "1", "2"], ["ParamSpec", "1", "0", "1"], ["TypeVarTuple", "0", "0", "0"]]),
        )
        assert_that(
            _table_rows(output, "Reason"),
            equal_to(
                [
                    [UNSAFE_RULES[UnsafeReason.DECLARED_TYPEVAR_EXPORTED].message, "2"],
                    [UNSAFE_RULES[UnsafeReason.PEP696_VERSION_GATE].message, "1"],
                ],
            ),
        )


_COMMIT_SUBJECT = "Convert type parameters to PEP 695 syntax in "
_DEAD_TYPEVAR_SOURCE = 'from typing import TypeVar\n\nT_FreqStr = TypeVar("T_FreqStr")\n'
_TWELVE_TYPEVARS_SOURCE = "from typing import TypeVar\n\n" + "".join(
    f'T{n:02} = TypeVar("T{n:02}")\n\n\ndef f{n:02}(x: T{n:02}) -> T{n:02}:\n    return x\n\n\n' for n in range(1, 13)
)


class TestCommitSummary:
    """main(): the commit-style message printed after the progress lines and written at the end of the report."""

    @pytest.mark.parametrize(
        ("files", "expected"),
        [
            pytest.param(
                {"a.py": LEGACY_TYPEVAR_SOURCE},
                "Convert type parameters to PEP 695 syntax in 1 file (Python 3.12+).\n\n- converted to PEP 695 in functions: T",
                id="converted-only",
            ),
            pytest.param(
                {"a.py": LEGACY_TYPEVAR_SOURCE, "b.py": LEGACY_TYPEVAR_SOURCE},
                "Convert type parameters to PEP 695 syntax in 2 files (Python 3.12+).\n\n- converted to PEP 695 in functions: T (2 files)",
                id="name-counted-per-file",
            ),
            pytest.param(
                {"a.py": UNSAFE_TYPEVAR_SOURCE, "b.py": _DEAD_TYPEVAR_SOURCE},
                "Convert type parameters to PEP 695 syntax in 2 files (Python 3.12+).\n\n"
                "- converted to PEP 695 in functions: T\n"
                "- unused declaration removed: T_FreqStr\n\n"
                f"1 file left for manual review: {UNSAFE_RULES[UnsafeReason.DECLARED_TYPEVAR_EXPORTED].message} (1).",
                id="removed-and-left-for-review",
            ),
            pytest.param(
                {"a.py": _TWELVE_TYPEVARS_SOURCE},
                "Convert type parameters to PEP 695 syntax in 1 file (Python 3.12+).\n\n"
                "- converted to PEP 695 in functions: T01, T02, T03, T04, T05, T06, T07, T08, T09, T10 and 2 more",
                id="long-list-is-capped",
            ),
            pytest.param(
                {"a.py": "def identity[_T](x: _T) -> _T:\n    return x\n"},
                "Modernize 1 file (Python 3.12+).\n\n- leading underscore removed: _T",
                id="renamed-only",
            ),
            pytest.param(
                {"a.py": _DEAD_TYPEVAR_SOURCE},
                "Modernize 1 file (Python 3.12+).\n\n- unused declaration removed: T_FreqStr",
                id="removed-only",
            ),
        ],
    )
    def test_lists_what_changed_per_action_and_what_is_left_for_review(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        files: dict[str, str],
        expected: str,
    ) -> None:
        """Names are grouped by what was done to them, with the files they were fixed in; leftover review is summarised by reason.

        The subject names PEP 695 only when a function was converted.
        """
        for name, source in files.items():
            (tmp_path / name).write_text(source)

        report = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF)

        output = capsys.readouterr().out
        summary = output[output.index(expected.splitlines()[0]) :].strip()
        assert_that(summary, equal_to(expected))
        assert_that(report, contains_string(f"**COMMIT MESSAGE**\n\n```text\n{expected}\n```"))

    def test_no_message_when_no_file_was_modified(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """A run that changes nothing prints no commit message and the report has no commit message section."""
        (tmp_path / "a.py").write_text("x = 1\n")

        report = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF)

        assert_that(capsys.readouterr().out, not_(contains_string(_COMMIT_SUBJECT)))
        assert_that(report, not_(contains_string("COMMIT MESSAGE")))


_DEFAULT_TYPEVAR_SOURCE = LEGACY_TYPEVAR_SOURCE.replace('TypeVar("T")', 'TypeVar("T", default=int)')


class TestManualReviewLine:
    """main(): what is left for manual review is printed also when no file was modified."""

    @pytest.mark.parametrize(
        ("file_count", "expected"),
        [
            pytest.param(1, "1 file left for manual review", id="one-file"),
            pytest.param(2, "2 files left for manual review", id="two-files"),
        ],
    )
    def test_review_line_is_printed_when_nothing_was_modified(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        file_count: int,
        expected: str,
    ) -> None:
        """Without --report, a run whose only outcome is refusals prints the review line, and no commit message."""
        paths = [tmp_path / f"mod_{index}.py" for index in range(file_count)]
        for path in paths:
            path.write_text(_DEFAULT_TYPEVAR_SOURCE)

        migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF])

        output = capsys.readouterr().out
        message = UNSAFE_RULES[UnsafeReason.PEP696_VERSION_GATE].message
        assert_that(output, contains_string(f"{expected}: {message} ({file_count})."))
        assert_that(output, not_(contains_string(_COMMIT_SUBJECT)))
        assert_that([path.read_text() for path in paths], equal_to([_DEFAULT_TYPEVAR_SOURCE] * file_count))


class TestReportOutput:
    """main(): the report is written only to the --report file, never printed."""

    def test_report_is_not_printed_nor_written_without_report_flag(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """Without --report, the output has no report sections and no report file is created."""
        (tmp_path / "mod.py").write_text(UNSAFE_TYPEVAR_SOURCE)

        migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF])

        assert_that(capsys.readouterr().out, not_(contains_string("NEEDS MANUAL REVIEW")))
        assert_that(list(tmp_path.glob("*.md")), equal_to([]))

    @pytest.mark.parametrize(
        "report_path",
        [
            pytest.param("missing/report.md", id="missing-directory"),
            pytest.param("mod.py/report.md", id="parent-is-a-file"),
        ],
    )
    def test_report_outside_a_directory_is_a_usage_error_and_changes_nothing(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        report_path: str,
    ) -> None:
        """A --report path whose parent is not a directory exits with code 2, naming the parent, before any file changes."""
        target = tmp_path / "mod.py"
        target.write_text(LEGACY_TYPEVAR_SOURCE)

        with pytest.raises(SystemExit) as excinfo:
            migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF, "--report", str(tmp_path / report_path)])

        assert_that(excinfo.value.code, equal_to(2))
        assert_that(capsys.readouterr().err, contains_string(f"--report: directory does not exist: {(tmp_path / report_path).parent}"))
        assert_that(target.read_text(), equal_to(LEGACY_TYPEVAR_SOURCE))


class TestExclude:
    """main(): --exclude leaves shared declaration files and the imports of their names untouched, and reports them."""

    @pytest.mark.parametrize(
        ("shared_path", "excluded", "report_lines"),
        [
            pytest.param("shared.py", "shared.py", "**EXCLUDED (1 path, 1 file)**\n  `shared.py`\n", id="file"),
            pytest.param("pkg/shared.py", "pkg", "**EXCLUDED (1 path, 2 files)**\n  `pkg` (2 files)\n", id="directory"),
        ],
    )
    def test_excluded_file_and_its_importer_are_left_untouched_and_the_report_lists_it(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        shared_path: str,
        excluded: str,
        report_lines: str,
    ) -> None:
        """Neither file changes, the excluded path is listed and its files are not checked, and the name counts as ignored.

        A directory excludes every Python file under it and is listed with their number.
        """
        shared_source = 'from typing import TypeVar\n\nT = TypeVar("T")\n\n\ndef first(items: list[T]) -> T:\n    return items[0]\n'
        module = shared_path.removesuffix(".py").replace("/", ".")
        user_source = f"from {module} import T\n\n\ndef identity(x: T) -> T:\n    return x\n"
        shared = tmp_path / shared_path
        if shared.parent != tmp_path:
            shared.parent.mkdir()
            (shared.parent / "__init__.py").write_text("")
        shared.write_text(shared_source)
        (tmp_path / "user.py").write_text(user_source)

        output = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF, "--exclude", excluded)

        assert_that(shared.read_text(), equal_to(shared_source))
        assert_that((tmp_path / "user.py").read_text(), equal_to(user_source))
        assert_that(output, contains_string(report_lines))
        assert_that(capsys.readouterr().out, not_(contains_string("shared.py checked")))
        assert_that(
            _table_rows(output, "Kind"),
            equal_to([["TypeVar", "1", "0", "0", "1"], ["ParamSpec", "0", "0", "0", "0"], ["TypeVarTuple", "0", "0", "0", "0"]]),
        )

    def test_missing_path_is_a_usage_error(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """An --exclude path that is neither a file nor a directory exits with code 2, naming the path."""
        (tmp_path / "mod.py").write_text(LEGACY_TYPEVAR_SOURCE)

        with pytest.raises(SystemExit) as excinfo:
            migration.main([str(tmp_path), "--py", "3.12", "--exclude", "missing"])

        assert_that(excinfo.value.code, equal_to(2))
        assert_that(capsys.readouterr().err, contains_string("--exclude: path does not exist: missing"))
        assert_that((tmp_path / "mod.py").read_text(), equal_to(LEGACY_TYPEVAR_SOURCE))


class TestIgnoreLocalize:
    """main(): --ignore localize keeps every project import of a type parameter and reports the names left."""

    def test_importer_is_left_untouched_and_the_report_counts_the_name_as_ignored(self, tmp_path: Path) -> None:
        """The importer is unchanged, no file is listed as excluded, and the imported name counts as reported and ignored."""
        (tmp_path / "shared.py").write_text('from typing import TypeVar\n\nT = TypeVar("T")\n')
        user_source = "from shared import T\n\n\ndef identity(x: T) -> T:\n    return x\n"
        (tmp_path / "user.py").write_text(user_source)

        output = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF, "--ignore", "localize")

        assert_that((tmp_path / "user.py").read_text(), equal_to(user_source))
        assert_that(output, not_(contains_string("EXCLUDED (")))
        assert_that(_table_rows(output, "Kind")[0], equal_to(["TypeVar", "2", "0", "1", "1"]))


class TestPerFileProgressFeedback:
    """main(): prints a per-file progress line as each file is checked."""

    def test_progress_line_path_has_no_parent_segments(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        """A target containing `..` is normalized before its files are reported."""
        good = tmp_path / "good.py"
        good.write_text(LEGACY_TYPEVAR_SOURCE)
        (tmp_path / "sub").mkdir()

        migration.main([str(tmp_path / "sub" / ".."), "--py", "3.12"])

        output = capsys.readouterr().out
        assert_that(output, contains_string(f"File {good} checked."))
        assert_that(output, not_(contains_string("..")))


class TestMainBatchErrorIsolation:
    """main(): one bad file in a batch must not abort processing of the rest."""

    def test_one_bad_file_does_not_abort_the_batch(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        """A batch with one broken file still checks and converts the good file, prints the error, and exits with code 3."""
        good = tmp_path / "good.py"
        good.write_text(LEGACY_TYPEVAR_SOURCE)
        broken = tmp_path / "broken.py"
        broken.write_text("def broken(:\n")

        exit_code = migration.main([str(tmp_path), "--py", "3.12"])

        assert_that(exit_code, equal_to(3))
        output = capsys.readouterr().out
        assert_that(output, contains_string(f"File {good} checked."))
        assert_that(output, contains_string(f"File {broken} checked."))
        assert_that(output, contains_string(f"File {broken} failed: ParserSyntaxError: "))
        assert_that(output, not_(contains_string(f"File {good} failed")))
        assert_that(good.read_text(), contains_string("def identity[T]"))

    @pytest.mark.parametrize(
        "broken_source",
        [
            pytest.param("def broken(:\n", id="unclosed-parameters"),
            pytest.param("x = [1,\n", id="unclosed-list"),
        ],
    )
    def test_multiline_error_keeps_its_layout_in_a_code_block(self, tmp_path: Path, broken_source: str) -> None:
        """In the report, the error's first line follows the file name, and its other lines form a text code block."""
        (tmp_path / "broken.py").write_text(broken_source)
        with pytest.raises(cst.ParserSyntaxError) as excinfo:
            cst.parse_module(broken_source)
        first, *rest = f"ParserSyntaxError: {excinfo.value}".splitlines()

        output = _report_of(tmp_path, str(tmp_path), "--py", "3.12", *_NO_RUFF)

        block = "\n".join(f"  {line}" if line else "" for line in ["```text", *rest, "```"])
        assert_that(output, contains_string(f"**ERRORS (1)**\n  `broken.py`: {first}\n\n{block}"))


class TestMainFileEncoding:
    """main(): a file's encoding is never changed, and a file that is not UTF-8 is reported instead of aborting the run."""

    @pytest.mark.xfail(
        strict=True,
        reason="A UTF-8 byte order mark corrupts the rewritten file: https://github.com/TNO/Renaissance.Py/issues/153",
    )
    @pytest.mark.parametrize(
        "source",
        [
            pytest.param(LEGACY_TYPEVAR_SOURCE, id="lf"),
            pytest.param(LEGACY_TYPEVAR_SOURCE.replace("\n", "\r\n"), id="crlf"),
        ],
    )
    def test_modified_file_keeps_its_utf8_bom_and_still_parses(self, tmp_path: Path, source: str) -> None:
        """A file that starts with a UTF-8 byte order mark is converted, keeps the mark, and is valid Python afterwards."""
        target = tmp_path / "mod.py"
        target.write_bytes(codecs.BOM_UTF8 + source.encode("utf-8"))

        exit_code = migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF])

        assert_that(exit_code, equal_to(0))
        written = target.read_bytes()
        assert_that(written.startswith(codecs.BOM_UTF8), equal_to(obj=True))
        text = written.decode("utf-8-sig")
        ast.parse(text)
        assert_that(text, contains_string("def identity[T](x: T) -> T:"))

    @pytest.mark.parametrize(
        "content",
        [
            pytest.param("# café\nx = 1\n".encode("latin-1"), id="latin-1"),
            pytest.param("# café\nx = 1\n".encode("utf-16"), id="utf-16"),
        ],
    )
    def test_file_that_is_not_utf8_is_reported_and_the_rest_of_the_batch_is_converted(self, tmp_path: Path, content: bytes) -> None:
        """The undecodable file is listed under ERRORS and left byte-identical, and the other file is converted."""
        good = tmp_path / "good.py"
        good.write_text(LEGACY_TYPEVAR_SOURCE)
        undecodable = tmp_path / "undecodable.py"
        undecodable.write_bytes(content)

        report = tmp_path / "report.md"

        exit_code = migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF, "--report", str(report)])

        assert_that(exit_code, equal_to(3))
        assert_that(report.read_text(), contains_string("**ERRORS (1)**\n  `undecodable.py`"))
        assert_that(undecodable.read_bytes(), equal_to(content))
        assert_that(good.read_text(), contains_string("def identity[T]"))


@contextmanager
def _importable(directory: Path) -> Generator[None]:
    """Make the modules in directory importable, and forget the ones imported meanwhile."""
    with patch.dict(sys.modules), patch.object(sys, "path", [str(directory), *sys.path]):
        importlib.invalidate_caches()
        yield


def _function_using(name: str, imported: str) -> str:
    """Return the source of a function `name` whose signature uses the type parameter `imported`."""
    return f"\n\ndef {name}(x: {imported}) -> {imported}:\n    return x\n"


class TestMainProjectWideImportSafety:
    """main(): a type parameter imported by another file of the project is localized there, then removed from its origin."""

    @pytest.mark.parametrize(
        ("sources", "modules"),
        [
            pytest.param(
                {
                    "pkg/__init__.py": "",
                    "pkg/typing_mod.py": LEGACY_TYPEVAR_SOURCE,
                    "pkg/client.py": "from pkg.typing_mod import T" + _function_using("use", "T"),
                    "pkg/unused.py": "from pkg.typing_mod import T\n",
                },
                ["pkg.typing_mod", "pkg.client", "pkg.unused"],
                id="two-importers",
            ),
            pytest.param(
                {
                    "a.py": 'from typing import TypeVar\n\nT = TypeVar("T")' + _function_using("fa", "T"),
                    "b.py": "from a import T" + _function_using("fb", "T"),
                    "c.py": "from b import T" + _function_using("fc", "T"),
                },
                ["a", "b", "c"],
                id="chain-origin-sorted-first",
            ),
            pytest.param(
                {
                    "a.py": "from b import T" + _function_using("fa", "T"),
                    "b.py": "from c import T" + _function_using("fb", "T"),
                    "c.py": 'from typing import TypeVar\n\nT = TypeVar("T")' + _function_using("fc", "T"),
                },
                ["a", "b", "c"],
                id="chain-origin-sorted-last",
            ),
            pytest.param(
                {
                    "a.py": 'from typing import TypeVar\n\nT = TypeVar("T")\n\nfrom b import U' + _function_using("fa", "U"),
                    "b.py": 'from typing import TypeVar\n\nU = TypeVar("U")\n\nfrom a import T' + _function_using("fb", "T"),
                },
                ["a", "b"],
                id="import-cycle",
            ),
        ],
    )
    def test_declaration_is_removed_once_every_importer_is_localized(
        self, tmp_path: Path, sources: dict[str, str], modules: list[str]
    ) -> None:
        """One run leaves no legacy declaration in any file, converts every function, and every module still imports.

        The report counts each file once and leaves nothing for manual review.
        """
        for relative, source in sources.items():
            (tmp_path / relative).parent.mkdir(exist_ok=True)
            (tmp_path / relative).write_text(source)
        report = tmp_path / "report.md"

        exit_code = migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF, "--report", str(report)])

        assert_that(exit_code, equal_to(0))
        report_text = report.read_text()
        assert_that(report_text, contains_string(f"Processed {len(sources)} files"))
        assert_that(report_text, contains_string("NEEDS MANUAL REVIEW (0)"))
        for relative in sources:
            text = (tmp_path / relative).read_text()
            assert_that(text, not_(contains_string("TypeVar(")))
            assert_that(text, not_(matches_regexp(r"def \w+\(")))
        with _importable(tmp_path):
            for module in modules:
                importlib.import_module(module)

    @pytest.mark.parametrize(
        "import_line", [pytest.param("from pkg.base import T", id="absolute"), pytest.param("from .base import T", id="relative")]
    )
    def test_name_re_exported_via_dunder_all_stays_the_same_object(self, tmp_path: Path, import_line: str) -> None:
        """A package re-exporting T via `__all__` is left untouched, so it and its origin still bind the same T."""
        package = tmp_path / "pkg"
        package.mkdir()
        init_source = f'{import_line}\n\n__all__ = ["T"]\n'
        (package / "__init__.py").write_text(init_source)
        base_source = 'from typing import TypeVar\n\nT = TypeVar("T")\n\n\ndef first(items: list[T]) -> T:\n    return items[0]\n'
        (package / "base.py").write_text(base_source)

        migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF])

        assert_that((package / "__init__.py").read_text(), equal_to(init_source))
        base_text = (package / "base.py").read_text()
        assert_that(base_text, contains_string('T = TypeVar("T")'))
        assert_that(base_text, contains_string("def first[T](items: list[T]) -> T:"))
        with _importable(tmp_path):
            pkg, base = importlib.import_module("pkg"), importlib.import_module("pkg.base")
            assert_that(pkg.T, same_instance(base.T))

    def test_declaration_that_another_file_imports_lazily_is_kept(self, tmp_path: Path) -> None:
        """A lazy import of T stays as it is, and T still resolves through it after the run."""
        (tmp_path / "shapes.py").write_text(LEGACY_TYPEVAR_SOURCE)
        client_source = "lazy from shapes import T\n"
        (tmp_path / "client.py").write_text(client_source)

        exit_code = migration.main([str(tmp_path), "--py", "3.15", *_NO_RUFF])

        assert_that(exit_code, equal_to(0))
        assert_that((tmp_path / "shapes.py").read_text(), contains_string("def identity[T](x: T) -> T:"))
        assert_that((tmp_path / "client.py").read_text(), equal_to(client_source))
        with _importable(tmp_path):
            client_module, shapes = importlib.import_module("client"), importlib.import_module("shapes")
            assert_that(client_module.T, same_instance(shapes.T))

    @pytest.mark.xfail(
        strict=True,
        reason="`import *` is not checked when deciding whether a declaration is imported elsewhere in the project: "
        "see 'imported by another project file' in docs/user/features/type-parameter-modernization.md",
    )
    @pytest.mark.parametrize(
        ("package", "import_line"),
        [
            pytest.param("", "from origin import *", id="absolute"),
            pytest.param("pkg", "from .origin import *", id="relative"),
        ],
    )
    def test_origin_declaration_survives_a_star_import_of_its_module(self, tmp_path: Path, package: str, import_line: str) -> None:
        """A declaration that another file reaches through `import *` is kept, and that file is left untouched."""
        directory = tmp_path / package
        directory.mkdir(exist_ok=True)
        if package:
            (directory / "__init__.py").write_text("")
        origin = directory / "origin.py"
        origin.write_text(LEGACY_TYPEVAR_SOURCE)
        consumer = directory / "consumer.py"
        consumer_source = f"{import_line}\n\n\ndef use(x: T) -> T:\n    return x\n"
        consumer.write_text(consumer_source)

        exit_code = migration.main([str(tmp_path), "--py", "3.12", *_NO_RUFF])

        assert_that(exit_code, equal_to(0))
        assert_that(origin.read_text(), contains_string('T = TypeVar("T")'))
        assert_that(consumer.read_text(), equal_to(consumer_source))

    @pytest.mark.parametrize("target_arg", [pytest.param(".", id="dot"), pytest.param("pkg", id="subdirectory")])
    def test_origin_declaration_survives_with_relative_target(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        target_arg: str,
    ) -> None:
        """A relative target path still protects a declaration another file of the batch reads as a module attribute."""
        pkg = tmp_path / "pkg"
        pkg.mkdir()
        (pkg / "typing_mod.py").write_text(LEGACY_TYPEVAR_SOURCE)
        client_source = "from . import typing_mod" + _function_using("use", "typing_mod.T")
        (pkg / "client.py").write_text(client_source)
        monkeypatch.chdir(tmp_path)

        exit_code = migration.main([target_arg, "--py", "3.12", *_NO_RUFF])

        assert_that(exit_code, equal_to(0))
        typing_mod_text = (pkg / "typing_mod.py").read_text()
        assert_that(typing_mod_text, contains_string('T = TypeVar("T")'))
        assert_that(typing_mod_text, contains_string("def identity[T](x: T) -> T:"))
        assert_that((pkg / "client.py").read_text(), equal_to(client_source))


class TestPyVersionFlag:
    """main(): the required --py flag alone sets the target's minimum Python version."""

    @pytest.mark.parametrize(
        ("py_version", "expected", "unexpected"),
        [
            pytest.param("3.12", 'T = TypeVar("T", default=int)', "def identity[", id="3.12-default-kept"),
            pytest.param("3.13", "def identity[T = int]", 'T = TypeVar("T", default=int)', id="3.13-default-converted"),
        ],
    )
    def test_py_flag_gates_rewrites(self, tmp_path: Path, py_version: str, expected: str, unexpected: str) -> None:
        """--py decides whether a type parameter default (PEP 696) is converted."""
        target = tmp_path / "mod.py"
        target.write_text(LEGACY_TYPEVAR_SOURCE.replace('TypeVar("T")', 'TypeVar("T", default=int)'))

        exit_code = migration.main([str(target), "--py", py_version])

        assert_that(exit_code, equal_to(0))
        written = target.read_text()
        assert_that(written, contains_string(expected))
        assert_that(written, not_(contains_string(unexpected)))

    @pytest.mark.parametrize(
        ("bad_args", "expected_error"),
        [
            pytest.param([], "the following arguments are required: --py", id="flag-missing"),
            pytest.param(["--py", "3.x"], "expected MAJOR.MINOR (e.g. 3.12), got '3.x'", id="non-numeric"),
        ],
    )
    def test_bad_version_arguments_are_usage_errors(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        bad_args: list[str],
        expected_error: str,
    ) -> None:
        """A missing or malformed --py flag exits with code 2 and an error saying what is wrong with it."""
        target = tmp_path / "mod.py"
        target.write_text(LEGACY_TYPEVAR_SOURCE)

        with pytest.raises(SystemExit) as excinfo:
            migration.main([str(target), *bad_args])

        assert_that(excinfo.value.code, equal_to(2))
        assert_that(capsys.readouterr().err, contains_string(expected_error))


_TYPE_CHECKING_SOURCE = textwrap.dedent("""\
    from typing import TYPE_CHECKING

    if TYPE_CHECKING:
        from collections.abc import Callable
        from pathlib import Path


    def run(func: Callable[[], Path]) -> Path:
        return func()
    """)

_LAZY_SOURCE = textwrap.dedent("""\
    lazy from collections.abc import Callable
    lazy from pathlib import Path


    def run(func: Callable[[], Path]) -> Path:
        return func()
    """)


class TestLazyImports:
    """main(): from --py 3.15 on, the imports of TYPE_CHECKING blocks become lazy imports."""

    @pytest.mark.parametrize(
        ("py_version", "expected"),
        [
            pytest.param("3.14", _TYPE_CHECKING_SOURCE, id="3.14-unchanged"),
            pytest.param("3.15", _LAZY_SOURCE, id="3.15-converted"),
        ],
    )
    def test_py_flag_decides_whether_imports_become_lazy(self, tmp_path: Path, py_version: str, expected: str) -> None:
        """Below 3.15 the file is unchanged; from 3.15 on its imports are lazy and the ruff step drops TYPE_CHECKING."""
        target = tmp_path / "mod.py"
        target.write_text(_TYPE_CHECKING_SOURCE)

        exit_code = migration.main([str(target), "--py", py_version])

        assert_that(exit_code, equal_to(0))
        assert_that(target.read_text(), equal_to(expected))

    @pytest.mark.parametrize(
        ("source", "entry", "summary"),
        [
            pytest.param(
                _TYPE_CHECKING_SOURCE,
                "    2 imports made lazy\n",
                "Modernize 1 file (Python 3.15+).\n\n- TYPE_CHECKING imports made lazy: 2",
                id="only-lazy-imports",
            ),
            pytest.param(
                "if TYPE_CHECKING:\n    import os\n    lazy import sys\nif False:\n    from a import b, c\n",
                "    3 imports made lazy\n",
                "Modernize 1 file (Python 3.15+).\n\n- TYPE_CHECKING imports made lazy: 3",
                id="two-blocks",
            ),
            pytest.param(
                f"if False:\n    import os\n\n{LEGACY_TYPEVAR_SOURCE}",
                "    `T`: converted to PEP 695 in functions\n    1 import made lazy\n",
                "Modernize 1 file (Python 3.15+).\n\n- converted to PEP 695 in functions: T\n- TYPE_CHECKING imports made lazy: 1",
                id="with-a-type-parameter",
            ),
        ],
    )
    def test_report_and_commit_message_count_the_imports(self, tmp_path: Path, source: str, entry: str, summary: str) -> None:
        """The file is modified, not clean, with its number of lazy imports after its type parameters."""
        target = tmp_path / "mod.py"
        target.write_text(source)

        report = _report_of(tmp_path, str(target), "--py", "3.15", *_NO_RUFF)

        assert_that(report, contains_string("1 modified, 0 need manual review, 0 clean, 0 errors"))
        assert_that(report, contains_string(f"**MODIFIED (1)**\n  `mod.py`\n{entry}"))
        assert_that(report, contains_string(f"**COMMIT MESSAGE**\n\n```text\n{summary}\n```"))

    def test_type_parameter_imported_in_a_block_survives_a_second_run(self, tmp_path: Path) -> None:
        """The origin keeps its declaration, so T still resolves through the lazy import after each run."""
        (tmp_path / "shapes.py").write_text(LEGACY_TYPEVAR_SOURCE)
        client = tmp_path / "client.py"
        client.write_text("from typing import TYPE_CHECKING\n\nif TYPE_CHECKING:\n    from shapes import T\n")

        for _ in range(2):
            migration.main([str(tmp_path), "--py", "3.15", *_NO_RUFF])

            assert_that(client.read_text(), contains_string("\nlazy from shapes import T\n"))
            with _importable(tmp_path):
                client_module, shapes = importlib.import_module("client"), importlib.import_module("shapes")
                assert_that(client_module.T, same_instance(shapes.T))

    def test_error_in_one_file_does_not_abort_the_batch(self, tmp_path: Path, mocker: MockerFixture) -> None:
        """The file that raises is listed under ERRORS with exit code 3, and the next file is still converted."""
        (tmp_path / "bad.py").write_text(_TYPE_CHECKING_SOURCE)
        good = tmp_path / "good.py"
        good.write_text(_TYPE_CHECKING_SOURCE)
        run = TypeCheckingToLazy.run

        def run_unless_bad(recipe: TypeCheckingToLazy) -> None:
            """Raise for bad.py, and run the recipe for any other file."""
            if recipe.filename.endswith("bad.py"):
                message = "cannot rewrite"
                raise ValueError(message)
            run(recipe)

        mocker.patch.object(TypeCheckingToLazy, "run", run_unless_bad)
        report = tmp_path / "report.md"

        exit_code = migration.main([str(tmp_path), "--py", "3.15", *_NO_RUFF, "--report", str(report)])

        assert_that(exit_code, equal_to(3))
        assert_that(report.read_text(), contains_string("**ERRORS (1)**\n  `bad.py`: ValueError: cannot rewrite"))
        assert_that(good.read_text(), contains_string("lazy from pathlib import Path\n"))

    def test_excluded_file_keeps_its_block(self, tmp_path: Path) -> None:
        """A file given to --exclude is left untouched."""
        target = tmp_path / "mod.py"
        target.write_text(_TYPE_CHECKING_SOURCE)

        migration.main([str(tmp_path), "--py", "3.15", *_NO_RUFF, "--exclude", "mod.py"])

        assert_that(target.read_text(), equal_to(_TYPE_CHECKING_SOURCE))


_ONE_CHANGE_PER_RULE_SOURCE = textwrap.dedent("""\
    from typing import TYPE_CHECKING, TypeVar

    if TYPE_CHECKING:
        from pathlib import Path

    T = TypeVar("T")
    Unused = TypeVar("Unused")


    def identity(x: T) -> T:
        return x


    def first[_K](items: list[_K]) -> _K:
        return items[0]


    def parent(path: Path) -> Path:
        return path.parent


    class Shape:
        def copy[S](self: S) -> S:
            return self
    """)

_UNCHANGED_AND_CHANGED_PER_RULE = {
    "self-type": (contains_string("def copy[S](self: S) -> S:"), contains_string("def copy(self) -> Self:")),
    "pep695": (contains_string("def identity(x: T) -> T:"), contains_string("def identity[T](x: T) -> T:")),
    "orphans": (contains_string('Unused = TypeVar("Unused")'), not_(contains_string("Unused"))),
    "private-names": (contains_string("def first[_K](items: list[_K]) -> _K:"), contains_string("def first[K](items: list[K]) -> K:")),
    "lazy-imports": (contains_string("if TYPE_CHECKING:"), contains_string("lazy from pathlib import Path")),
}


class TestRuleSelection:
    """main(): --select and --ignore choose the rules that run."""

    @pytest.mark.parametrize("rule", [pytest.param(rule, id=rule) for rule in _UNCHANGED_AND_CHANGED_PER_RULE])
    def test_selected_rule_is_the_only_one_that_changes_the_file(self, tmp_path: Path, rule: str) -> None:
        """Every rule has work in the file; only the selected one does it, and the ruff rules are not run."""
        target = tmp_path / "mod.py"
        target.write_text(_ONE_CHANGE_PER_RULE_SOURCE)

        exit_code = migration.main([str(target), "--py", "3.15", "--select", rule])

        assert_that(exit_code, equal_to(0))
        written = target.read_text()
        for other, (unchanged, changed) in _UNCHANGED_AND_CHANGED_PER_RULE.items():
            assert_that(written, changed if other == rule else unchanged)

    @pytest.mark.parametrize(
        ("rule_args", "expected_error"),
        [
            pytest.param(["--select", "pep696"], "unknown rule 'pep696'", id="unknown-rule"),
            pytest.param(["--ignore", "pep696"], "unknown rule 'pep696'", id="unknown-ignored-rule"),
            pytest.param(["--select", "localize"], "localize requires pep695", id="localize-without-pep695"),
            pytest.param(["--select", "lazy-imports"], "lazy-imports requires --py 3.15 or higher", id="lazy-imports-below-3.15"),
        ],
    )
    def test_impossible_selection_is_a_usage_error_and_changes_nothing(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
        rule_args: list[str],
        expected_error: str,
    ) -> None:
        """A rule that does not exist or cannot run as selected exits with code 2, saying why, before any file changes."""
        target = tmp_path / "mod.py"
        target.write_text(_ONE_CHANGE_PER_RULE_SOURCE)

        with pytest.raises(SystemExit) as excinfo:
            migration.main([str(target), "--py", "3.12", *rule_args])

        assert_that(excinfo.value.code, equal_to(2))
        assert_that(capsys.readouterr().err, contains_string(expected_error))
        assert_that(target.read_text(), equal_to(_ONE_CHANGE_PER_RULE_SOURCE))
