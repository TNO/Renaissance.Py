# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the PyHamcrest style guard rail in tools/check_hamcrest.py.

The `tools` directory is not on the pytest `pythonpath`, so the script is loaded from its path.
The examples are source text in strings, which the checker itself never reports.
"""

import importlib.util
import textwrap
from pathlib import Path
lazy from types import ModuleType

import pytest
from hamcrest import assert_that, contains_string, empty, equal_to

ROOT = Path(__file__).resolve().parents[2]


def _load_check_hamcrest() -> ModuleType:
    """Import tools/check_hamcrest.py as a module."""
    path = ROOT / "tools" / "check_hamcrest.py"
    spec = importlib.util.spec_from_file_location("check_hamcrest", path)
    if spec is None or spec.loader is None:
        message = f"cannot load {path}"
        raise RuntimeError(message)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_hamcrest = _load_check_hamcrest()

IMPORTS = "from hamcrest import *\n"


def _findings(source: str, imports: str = IMPORTS) -> list[tuple[str, str]]:
    """Return the (rule, replacement) pair of every finding in `source`, preceded by `imports`."""
    code = imports + textwrap.dedent(source)
    return [(finding.rule, finding.replacement) for finding in check_hamcrest.findings_in_source(code.encode(), Path("sample.py"))]


@pytest.mark.parametrize(
    ("assertion", "expected"),
    [
        ("assert_that(x, is_(has_length(1)))", ("is-matcher", "has_length(1)")),
        ("assert_that(x, is_(42))", ("is-value", "equal_to(42)")),
        ("assert_that(x, is_(expected))", ("is-value", "equal_to(expected)")),
        ("assert_that(x, is_(Path))", ("is-class", "instance_of(Path)")),
        ("assert_that(x, is_(None))", ("is-none", "none()")),
        ("assert_that(x, is_not(42))", ("is-not", "not_(equal_to(42))")),
        ("assert_that(x, is_not(None))", ("is-not", "not_none()")),
        ("assert_that(x, is_not(empty()))", ("is-not", "not_(empty())")),
        ("assert_that(x, not_(42))", ("not-value", "not_(equal_to(42))")),
        ("assert_that(x, not_(None))", ("not-value", "not_none()")),
    ],
)
def test_each_row_of_the_table_is_reported_with_its_replacement(assertion: str, expected: tuple[str, str]) -> None:
    """Assert each replacement from the rule table is suggested for its form."""
    assert_that(_findings(assertion), equal_to([expected]))


def test_is_with_a_call_hints_that_the_call_may_return_a_matcher() -> None:
    """Assert is_ around a call outside PyHamcrest is reported as a value, with a hint for a custom matcher."""
    findings = check_hamcrest.findings_in_source(f"{IMPORTS}assert_that(x, is_(len(y)))\n".encode(), Path("sample.py"))
    assert_that([(finding.rule, finding.replacement) for finding in findings], equal_to([("is-value", "equal_to(len(y))")]))
    assert_that(findings[0].message, contains_string("drop is_ instead"))


@pytest.mark.parametrize(
    "imports",
    [
        "from hamcrest import *\n",
        "from hamcrest import assert_that, is_\n",
        "from hamcrest import assert_that\nfrom hamcrest import is_ as is_a\n",
        "from hamcrest import assert_that\nfrom hamcrest.core.core.is_ import is_\n",
    ],
)
def test_star_explicit_aliased_and_submodule_imports_are_resolved(imports: str) -> None:
    """Assert is_ is found however it is imported from PyHamcrest."""
    call = "is_a(42)" if "is_a" in imports else "is_(42)"
    assert_that(_findings(f"assert_that(x, {call})", imports), equal_to([("is-value", "equal_to(42)")]))


def test_module_import_is_resolved() -> None:
    """Assert is_ is found when it is reached through an imported hamcrest module."""
    assert_that(_findings("h.assert_that(x, h.is_(42))", "import hamcrest as h\n"), equal_to([("is-value", "equal_to(42)")]))


def test_is_outside_hamcrest_is_ignored() -> None:
    """Assert a function called is_ is not reported when the module does not import it from PyHamcrest."""
    assert_that(_findings("def is_(value):\n    return value\n\nis_(42)\n", imports=""), empty())


def test_local_is_shadows_the_star_import() -> None:
    """Assert a module's own is_ is not mistaken for PyHamcrest's when PyHamcrest is star-imported."""
    assert_that(_findings("def is_(value):\n    return value\n\nis_(42)\n"), empty())


def test_strings_and_comments_are_ignored() -> None:
    """Assert source text in a string or a comment is never reported."""
    assert_that(_findings('code = "assert_that(x, is_(42))"  # assert_that(x, is_not(None))\n'), empty())


def test_module_without_hamcrest_is_ignored() -> None:
    """Assert a module that does not import PyHamcrest has no findings."""
    assert_that(_findings("assert_that(x, is_(42))\n", imports=""), empty())


def test_unparsable_module_is_skipped() -> None:
    """Assert a module that cannot be parsed has no findings instead of failing the check."""
    assert_that(_findings("assert_that(x, is_(42)\n"), empty())


def test_python_not_on_a_matcher_is_reported() -> None:
    """Assert Python's not applied to a matcher is reported with not_, as it only checks the first argument's truthiness."""
    assert_that(_findings("assert_that(x, not is_in(y))"), equal_to([("python-not", "not_(is_in(y))")]))


def test_python_not_on_a_matcher_variable_suggests_not() -> None:
    """Assert not_ is also suggested when the negated name holds a matcher."""
    assert_that(_findings("expected = empty()\nassert_that(x, not expected)\n"), equal_to([("python-not", "not_(expected)")]))


def test_python_not_on_a_value_suggests_equal_to_its_negation() -> None:
    """Assert Python's not applied to a non-matcher is reported, suggesting a comparison with the negated value."""
    assert_that(_findings("assert_that(x, not flag)"), equal_to([("python-not", "equal_to(not flag)")]))


def test_python_not_on_a_call_hints_that_the_call_may_return_a_matcher() -> None:
    """Assert Python's not applied to a call outside PyHamcrest suggests equal_to, with a hint for a custom matcher."""
    findings = check_hamcrest.findings_in_source(f"{IMPORTS}assert_that(x, not f())\n".encode(), Path("sample.py"))
    assert_that([(finding.rule, finding.replacement) for finding in findings], equal_to([("python-not", "equal_to(not f())")]))
    assert_that(findings[0].message, contains_string("use not_(f()) instead"))


def test_variable_as_reason_is_reported() -> None:
    """Assert a variable second argument is reported, as it is the failure message rather than a matcher."""
    assert_that(_findings("assert_that(x, op)"), equal_to([("reason-variable", "equal_to(op)")]))


def test_variable_holding_a_matcher_is_not_reported() -> None:
    """Assert a variable assigned a matcher may be passed as the matcher."""
    assert_that(_findings("expected = has_length(3)\nassert_that(x, expected)\nassert_that(y, not_(expected))\n"), empty())


def test_constant_as_reason_is_reported() -> None:
    """Assert a non-string constant second argument is reported, as it is the failure message."""
    assert_that(_findings("assert_that(variants, 1)"), equal_to([("reason-constant", "equal_to(1)")]))


@pytest.mark.parametrize("reason", ['"must hold"', 'f"must hold for {x}"'])
def test_string_reason_is_not_reported(reason: str) -> None:
    """Assert the truthy form with a string reason is not reported."""
    assert_that(_findings(f"assert_that(x, {reason})"), empty())


@pytest.mark.parametrize("bound", ["greater_than(0)", "greater_than_or_equal_to(1)"])
def test_indirect_not_empty_is_reported(bound: str) -> None:
    """Assert a length bound that only states 'not empty' is reported with not_(empty())."""
    assert_that(_findings(f"assert_that(x, has_length({bound}))"), equal_to([("not-empty", "not_(empty())")]))


@pytest.mark.parametrize("bound", ["greater_than(1)", "greater_than(10)", "greater_than_or_equal_to(2)", "less_than(5)", "3"])
def test_real_length_bounds_are_not_reported(bound: str) -> None:
    """Assert a length bound that really constrains the length is left alone."""
    assert_that(_findings(f"assert_that(x, has_length({bound}))"), empty())


@pytest.mark.parametrize("bound", ["greater_than_or_equal_to(0)", "greater_than(-1)"])
def test_length_tautology_is_reported(bound: str) -> None:
    """Assert a length bound that every length satisfies is reported."""
    assert_that(_findings(f"assert_that(x, has_length({bound}))"), equal_to([("tautology", "")]))


@pytest.mark.parametrize("matcher", ["equal_to", "same_instance"])
def test_comparing_an_expression_with_itself_is_reported(matcher: str) -> None:
    """Assert an assertion that compares an expression with itself is reported."""
    assert_that(_findings(f"assert_that(a.b[0], {matcher}(a.b[0]))"), equal_to([("tautology", "")]))


def test_comparing_different_expressions_is_not_reported() -> None:
    """Assert comparing two different expressions is not mistaken for a tautology."""
    assert_that(_findings("assert_that(a.b[0], equal_to(a.b[1]))"), empty())


def test_negated_custom_matcher_is_not_reported() -> None:
    """Assert not_ around a call outside PyHamcrest is accepted, as the call may return a custom matcher."""
    assert_that(_findings("assert_that(x, not_(matches_pattern(p)))"), empty())


def test_suppression_comment_silences_its_rule() -> None:
    """Assert a suppression comment on any line of the reported call silences that rule only."""
    source = """\
        assert_that(x, is_(42))  # check_hamcrest: ignore[is-value]
        assert_that(
            x,
            is_(43),  # check_hamcrest: ignore[is-value]
        )
        assert_that(x, is_(44))  # check_hamcrest: ignore[is-none]
        """
    assert_that(_findings(source), equal_to([("is-value", "equal_to(44)")]))


def test_finding_is_described_with_file_line_and_column(tmp_path: Path) -> None:
    """Assert a finding is reported as path:line:col with its rule and replacement."""
    path = tmp_path / "test_sample.py"
    findings = check_hamcrest.findings_in_source(f"{IMPORTS}assert_that(x, is_(42))\n".encode(), path)
    assert_that(
        [finding.describe(tmp_path) for finding in findings],
        equal_to(["test_sample.py:2:16: is_(<value>) silently means equal_to [is-value] -> equal_to(42)"]),
    )


def test_excluded_hidden_and_cache_directories_are_skipped(tmp_path: Path) -> None:
    """Assert the test inputs listed in pyproject.toml, hidden directories and caches are not checked."""
    (tmp_path / "pyproject.toml").write_text('[tool.ruff]\nextend-exclude = [ "test/targets" ]\n')
    violation = f"{IMPORTS}assert_that(x, is_(42))\n"
    for relative in ("test/test_a.py", "test/targets/input.py", "test/.hidden/test_b.py", "test/__pycache__/test_c.py"):
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text(violation)
    findings = check_hamcrest.find_findings(tmp_path, ("test",))
    assert_that([finding.path.relative_to(tmp_path).as_posix() for finding in findings], equal_to(["test/test_a.py"]))


def test_main_fails_on_a_finding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Assert the script exits with 1 when it reports a finding and with 0 otherwise."""
    (tmp_path / "pyproject.toml").write_text("[tool.ruff]\n")
    (tmp_path / "test").mkdir()
    monkeypatch.setattr(check_hamcrest, "ROOT", tmp_path)
    monkeypatch.setattr(check_hamcrest, "CHECKED_DIRECTORIES", ("test",))
    assert_that(check_hamcrest.main(["--check"]), equal_to(check_hamcrest.EXIT_OK))
    (tmp_path / "test" / "test_a.py").write_text(f"{IMPORTS}assert_that(x, is_(42))\n")
    assert_that(check_hamcrest.main(["--check"]), equal_to(check_hamcrest.EXIT_VIOLATIONS))
