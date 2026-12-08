# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Guard rail for the PyHamcrest assertion style.

Every assertion states which comparison it makes, so a reader knows what is tested and a failure shows
the value under test. PyHamcrest's `is_` hides that comparison: `is_(x)` returns a matcher `x`
unchanged, turns a class into `instance_of(x)` and anything else into `equal_to(x)`. Therefore `is_` is
never used, and `not_` replaces `is_not`, whose type hints are incomplete. This script also reports
assertions that look valid but test less than they seem:

- `assert_that(x, not <...>)`: Python's `not` makes the second argument the constant `False`, so only the
  truthiness of `x` is checked.
- `assert_that(x, <variable or constant>)`: a second argument that is not a matcher is the failure
  message, so only the truthiness of `x` is checked.
- `has_length(greater_than(0))`: states "not empty" indirectly; `not_(empty())` says it directly.
- Tautologies such as `has_length(greater_than_or_equal_to(0))` and `equal_to(x)` on `x` itself.

The files under `CHECKED_DIRECTORIES` are parsed with `ast`, so strings and comments never count, and
names are resolved through each file's imports. A finding that is justified can be suppressed with a
`# check_hamcrest: ignore[<rule>]` comment on one of the lines of the reported code.

Run `python tools/check_hamcrest.py` locally, or `python tools/check_hamcrest.py --check` as CI does;
both report and neither writes.
"""

import argparse
import ast
import io
import re
import sys
import tokenize
import tomllib
from dataclasses import dataclass
from pathlib import Path
lazy from collections.abc import Iterable, Iterator

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT_FILE = ROOT / "pyproject.toml"
CHECKED_DIRECTORIES = ("test", "tools", "features")

EXIT_OK = 0
EXIT_VIOLATIONS = 1

# The matchers PyHamcrest exports; assert_that, calling and match_equality are not matchers.
MATCHERS = frozenset({
    "all_of", "any_of", "anything", "close_to", "contains", "contains_exactly", "contains_inanyorder",
    "contains_string", "described_as", "empty", "ends_with", "equal_to", "equal_to_ignoring_case",
    "equal_to_ignoring_whitespace", "greater_than", "greater_than_or_equal_to", "has_entries", "has_entry",
    "has_item", "has_items", "has_key", "has_length", "has_properties", "has_property", "has_string",
    "has_value", "instance_of", "is_", "is_in", "is_not", "less_than", "less_than_or_equal_to",
    "matches_regexp", "none", "not_", "not_none", "only_contains", "raises", "same_instance", "starts_with",
    "string_contains_in_order",
})  # fmt: skip
HAMCREST_NAMES = MATCHERS | {"assert_that", "calling", "match_equality"}
SELF_COMPARISONS = frozenset({"is_", "equal_to", "same_instance"})
SUPPRESSION = re.compile(r"check_hamcrest:\s*ignore\[([^\]]*)\]")


@dataclass(frozen=True)
class Finding:
    """An assertion that breaks the style rule, with the replacement to use instead."""

    path: Path
    line: int
    column: int
    rule: str
    message: str
    replacement: str

    def describe(self, relative_to: Path) -> str:
        """Return a one-line report naming the file, line and column, so terminals can link to it."""
        location = self.path.relative_to(relative_to) if self.path.is_relative_to(relative_to) else self.path
        suggestion = f" -> {self.replacement}" if self.replacement else ""
        return f"{location}:{self.line}:{self.column}: {self.message} [{self.rule}]{suggestion}"


@dataclass(frozen=True)
class Argument:
    """What a matcher argument is, as far as it can be told without running the code."""

    kind: str  # matcher, none, literal, class, value or call
    text: str


class _Names:
    """Resolve the names of one module to the PyHamcrest functions they refer to."""

    def __init__(self, tree: ast.Module) -> None:
        self.imported: dict[str, str] = {}
        self.modules: set[str] = set()
        star = False
        defined: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and _is_hamcrest(node.module):
                for alias in node.names:
                    if alias.name == "*":
                        star = True
                    else:
                        self.imported[alias.asname or alias.name] = alias.name
            elif isinstance(node, ast.Import):
                self.modules |= {alias.asname or alias.name for alias in node.names if _is_hamcrest(alias.name)}
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
                defined.add(node.name)
        if star:
            # A name the module defines itself shadows the star import.
            self.imported |= {name: name for name in HAMCREST_NAMES - defined if name not in self.imported}
        self.matcher_variables = {
            target.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Assign) and self.is_matcher_call(node.value)
            for target in node.targets
            if isinstance(target, ast.Name)
        }

    @property
    def uses_hamcrest(self) -> bool:
        return bool(self.imported or self.modules)

    def resolve(self, function: ast.expr) -> str | None:
        """Return the PyHamcrest name `function` refers to, or None when it is not PyHamcrest."""
        if isinstance(function, ast.Name):
            return self.imported.get(function.id)
        if isinstance(function, ast.Attribute) and ast.unparse(function.value) in self.modules:
            return function.attr if function.attr in HAMCREST_NAMES else None
        return None

    def call_name(self, node: ast.expr) -> str | None:
        """Return the PyHamcrest name `node` calls, or None when it is not such a call."""
        return self.resolve(node.func) if isinstance(node, ast.Call) else None

    def is_matcher_call(self, node: ast.expr) -> bool:
        return self.call_name(node) in MATCHERS

    def classify(self, node: ast.expr) -> Argument:
        """Classify a matcher argument; a CamelCase name is guessed to be a class."""
        text = ast.unparse(node)
        if self.is_matcher_call(node) or (isinstance(node, ast.Name) and node.id in self.matcher_variables):
            kind = "matcher"
        elif isinstance(node, ast.Constant) and node.value is None:
            kind = "none"
        elif _is_literal(node):
            kind = "literal"
        elif _looks_like_class(node):
            kind = "class"
        elif isinstance(node, ast.Call):
            kind = "call"
        else:
            kind = "value"
        return Argument(kind, text)


def _is_hamcrest(module: str | None) -> bool:
    return module is not None and (module == "hamcrest" or module.startswith("hamcrest."))


def _is_literal(node: ast.expr) -> bool:
    try:
        ast.literal_eval(node)
    except ValueError, TypeError, SyntaxError, MemoryError, RecursionError:
        return False
    return True


def _looks_like_class(node: ast.expr) -> bool:
    name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""
    return name[:1].isupper() and any(character.islower() for character in name)


def _integer(node: ast.expr) -> int | None:
    """Return the value of an integer literal, including a negative one, or None."""
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        value = _integer(node.operand)
        return None if value is None else -value
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    return None


class _Checker(ast.NodeVisitor):
    """Collect the findings of one module."""

    def __init__(self, path: Path, names: _Names) -> None:
        self.path = path
        self.names = names
        self.findings: list[Finding] = []

    def _report(self, node: ast.AST, rule: str, message: str, replacement: str = "") -> None:
        line, column = getattr(node, "lineno", 0), getattr(node, "col_offset", 0)
        self.findings.append(Finding(self.path, line, column + 1, rule, message, replacement))

    def visit_Call(self, node: ast.Call) -> None:
        name = self.names.resolve(node.func)
        if name == "is_" and len(node.args) == 1:
            self._check_is(node, self.names.classify(node.args[0]))
        elif name == "is_not" and len(node.args) == 1:
            self._report(node, "is-not", "use not_ instead of is_not", _negation(self.names.classify(node.args[0])))
        elif name == "not_" and len(node.args) == 1:
            self._check_not(node, self.names.classify(node.args[0]))
        elif name == "has_length" and len(node.args) == 1:
            self._check_has_length(node, node.args[0])
        elif name == "assert_that" and len(node.args) > 1:
            self._check_assert_that(node, node.args[0], node.args[1])
        self.generic_visit(node)

    def _check_is(self, node: ast.Call, argument: Argument) -> None:
        if argument.kind == "matcher":
            self._report(node, "is-matcher", "is_ only forwards to the matcher it wraps", argument.text)
        elif argument.kind == "none":
            self._report(node, "is-none", "is_(None) compares with ==; none() checks identity", "none()")
        elif argument.kind == "class":
            message = "is_(<class>) silently means instance_of (classified as a class from its CamelCase name, a guess)"
            self._report(node, "is-class", message, f"instance_of({argument.text})")
        else:
            message = "is_(<value>) silently means equal_to"
            if argument.kind == "call":
                message += " (if the call returns a matcher, drop is_ instead)"
            self._report(node, "is-value", message, f"equal_to({argument.text})")

    def _check_not(self, node: ast.Call, argument: Argument) -> None:
        # A call to a function outside PyHamcrest may return a custom matcher, so it is not reported.
        if argument.kind not in {"matcher", "call"}:
            self._report(node, "not-value", "not_ only wraps a matcher", _negation(argument))

    def _check_has_length(self, node: ast.Call, bound: ast.expr) -> None:
        comparison = self.names.call_name(bound)
        limit = _integer(bound.args[0]) if isinstance(bound, ast.Call) and len(bound.args) == 1 else None
        if limit is None:
            return
        if (comparison, limit) in {("greater_than", 0), ("greater_than_or_equal_to", 1)}:
            message = "states 'not empty' indirectly (equivalent only when the value is always a sized collection)"
            self._report(node, "not-empty", message, "not_(empty())")
        elif (comparison == "greater_than_or_equal_to" and limit <= 0) or (comparison == "greater_than" and limit < 0):
            self._report(node, "tautology", "a length is never negative, so this cannot fail")

    def _check_assert_that(self, node: ast.Call, actual: ast.expr, matcher: ast.expr) -> None:
        if isinstance(matcher, ast.UnaryOp) and isinstance(matcher.op, ast.Not):
            message = "Python's not makes the second argument the constant False, so only the truthiness of the first is checked"
            negated = self.names.classify(matcher.operand)
            if negated.kind == "matcher":
                self._report(node, "python-not", message, f"not_({negated.text})")
            else:
                if negated.kind == "call":
                    message += f" (if the call returns a matcher, use not_({negated.text}) instead)"
                self._report(node, "python-not", message, f"equal_to({ast.unparse(matcher)})")
        elif isinstance(matcher, ast.Constant) and not isinstance(matcher.value, str):
            message = "a constant second argument is the failure message, so only the truthiness is checked"
            self._report(node, "reason-constant", message, f"equal_to({ast.unparse(matcher)})")
        elif isinstance(matcher, ast.Name) and matcher.id not in self.names.matcher_variables:
            message = "a variable second argument is the failure message, so only the truthiness is checked"
            self._report(node, "reason-variable", message, f"equal_to({matcher.id})")
        elif (
            isinstance(matcher, ast.Call)
            and self.names.call_name(matcher) in SELF_COMPARISONS
            and len(matcher.args) == 1
            and ast.dump(matcher.args[0]) == ast.dump(actual)
        ):
            self._report(node, "tautology", "compares an expression with itself, so this cannot fail")


def _negation(argument: Argument) -> str:
    """Return the not_ form that negates what `argument` would have been matched against."""
    if argument.kind == "none":
        return "not_none()"
    if argument.kind == "matcher":
        return f"not_({argument.text})"
    if argument.kind == "class":
        return f"not_(instance_of({argument.text}))"
    return f"not_(equal_to({argument.text}))"


def suppressions(source: bytes) -> dict[int, set[str]]:
    """Return, per line, the rules a `# check_hamcrest: ignore[...]` comment suppresses."""
    result: dict[int, set[str]] = {}
    for token in tokenize.tokenize(io.BytesIO(source).readline):
        if token.type == tokenize.COMMENT and (match := SUPPRESSION.search(token.string)):
            result.setdefault(token.start[0], set()).update(rule.strip() for rule in match.group(1).split(","))
    return result


def findings_in_source(source: bytes, path: Path) -> list[Finding]:
    """Return the unsuppressed findings of one module's source; a module that cannot be parsed has none."""
    try:
        tree = ast.parse(source, filename=str(path))
        suppressed = suppressions(source)
    except SyntaxError, ValueError, tokenize.TokenError:
        return []
    names = _Names(tree)
    if not names.uses_hamcrest:
        return []
    checker = _Checker(path, names)
    checker.visit(tree)
    spans = {(node.lineno, node.col_offset + 1): node.end_lineno or node.lineno for node in ast.walk(tree) if isinstance(node, ast.Call)}
    return [
        finding
        for finding in checker.findings
        if not any(
            finding.rule in suppressed.get(line, set())
            for line in range(finding.line, spans.get((finding.line, finding.column), finding.line) + 1)
        )
    ]


def excluded_paths(root: Path) -> list[Path]:
    """Return the test inputs that `[tool.ruff] extend-exclude` in pyproject.toml lists."""
    with (root / "pyproject.toml").open("rb") as file:
        patterns: list[str] = tomllib.load(file)["tool"]["ruff"].get("extend-exclude", [])
    return [root / pattern for pattern in patterns]


def python_files(root: Path, directories: Iterable[str]) -> Iterator[Path]:
    """Yield the Python files below `directories`, skipping hidden directories, caches and test inputs."""
    excluded = excluded_paths(root)
    for directory in directories:
        for path in sorted((root / directory).rglob("*.py")):
            parts = path.relative_to(root).parts[:-1]
            if any(part.startswith(".") or part == "__pycache__" for part in parts):
                continue
            if any(path.is_relative_to(exclusion) for exclusion in excluded):
                continue
            yield path


def find_findings(root: Path, directories: Iterable[str] = CHECKED_DIRECTORIES) -> list[Finding]:
    """Return every unsuppressed finding below `directories`, ordered by file, line and column."""
    findings: list[Finding] = []
    for path in python_files(root, directories):
        findings += findings_in_source(path.read_bytes(), path)
    return sorted(findings, key=lambda finding: (str(finding.path), finding.line, finding.column))


def main(argv: list[str] | None = None) -> int:
    """Report the assertions that break the PyHamcrest style rule and fail on any."""
    parser = argparse.ArgumentParser(description="Check that PyHamcrest assertions state which comparison they make.")
    # --check mirrors tools/lint_budget.py; this check never writes, so it only documents the CI invocation.
    parser.add_argument("--check", action="store_true", help="only report, never write (used by CI; this check never writes)")
    parser.parse_args(argv)

    findings = find_findings(ROOT, CHECKED_DIRECTORIES)
    report = [finding.describe(ROOT) for finding in findings]
    if findings:
        report.append(f"\n{len(findings)} assertion(s) break the PyHamcrest style rule; see tools/check_hamcrest.py for the rules.")
        report.append("Suppress a justified exception with a `# check_hamcrest: ignore[<rule>]` comment.")
    else:
        report.append(f"PyHamcrest style check passed for {', '.join(CHECKED_DIRECTORIES)}.")
    print("\n".join(report))  # noqa: T201 (a script reports on stdout and stderr)
    return EXIT_VIOLATIONS if findings else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
