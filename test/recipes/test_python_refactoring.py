# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the PythonRefactoring recipe base class."""

import keyword
import textwrap
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from hamcrest import assert_that, calling, contains_string, equal_to, raises, same_instance
from hypothesis import given, settings
from hypothesis import strategies as st
lazy from pytest_mock import MockerFixture

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.syntax_tree.semantic_kind import SemanticKind
lazy from renaissance.integrations.python.ast.factory import PythonFactory


class TestPythonRefactoring:
    """AI: Tests for the PythonRefactoring recipe base class."""

    _LEAF_EXPR_STRATEGY = st.one_of(
        st.integers(min_value=-100, max_value=100).map(str),
        st.text(alphabet="abc ", min_size=0, max_size=6).map(repr),
    )
    _EXPR_STRATEGY = st.recursive(
        _LEAF_EXPR_STRATEGY,
        lambda child: st.builds(
            lambda fn_name, args: f"{fn_name}({', '.join(args)})",
            st.sampled_from(["inner", "g", "helper"]),
            st.lists(child, max_size=3),
        ),
        max_leaves=8,
    )
    _IDENTIFIER_STRATEGY = (
        st.from_regex(r"[A-Za-z_][A-Za-z0-9_]{0,30}", fullmatch=True)
        .filter(str.isidentifier)
        .filter(lambda name: not keyword.iskeyword(name))
    )

    def _patch_factory(
        self,
        mocker: MockerFixture,
        text: str = "pass",
        filename: str = "test_foo.py",
        node_class: type[PythonRstNode | PythonCstNode] = PythonRstNode,
    ) -> None:
        """Make PythonFactory.create return text parsed by node_class instead of reading filename from disk."""
        code = textwrap.dedent(text)
        mocker.patch(
            "renaissance.integrations.python.ast.factory.PythonFactory.create",
            return_value=node_class.load_from_text(code, filename),
        )

    # ------------------------------------------------------------------
    # replace_stmt
    # ------------------------------------------------------------------

    def test_replace_stmt_rewrites_matching_pattern(self, mocker: MockerFixture) -> None:
        """AI: Verify replace_stmt rewrites a statement matching an exact pattern."""
        self._patch_factory(
            mocker,
            """
            import unittest
            """,
            "test_foo.py",
        )
        subject = PythonRefactoring(Path("test_foo.py"))
        subject.in_memory = True
        subject.replace_stmt("import unittest", "import pytest\nfrom hamcrest import *")
        assert_that(subject.apply_to_string(), contains_string("import pytest"))
        assert_that(subject.apply_to_string(), contains_string("from hamcrest import *"))

    def test_replace_stmt_expands_variadic_captures(self, mocker: MockerFixture) -> None:
        """AI: Verify replace_stmt rewrites a statement matched via a variadic ($$symbols) capture."""
        self._patch_factory(
            mocker,
            """
            from unittest import TestCase, skip
            """,
            "test_foo.py",
        )
        subject = PythonRefactoring(Path("test_foo.py"))
        subject.in_memory = True
        subject.replace_stmt(
            "from unittest import TestCase,$$symbols",
            "import pytest\nfrom hamcrest import *",
        )
        assert_that(subject.apply_to_string(), contains_string("import pytest"))

    @pytest.mark.parametrize("node_class", [PythonRstNode, PythonCstNode])
    def test_replace_stmt_keeps_the_code_around_the_match(
        self, mocker: MockerFixture, node_class: type[PythonRstNode | PythonCstNode]
    ) -> None:
        """Verify replace_stmt replaces a statement with its captures and keeps the comments and semicolon around it."""
        self._patch_factory(mocker, "# a\nf(1, 2); y = 2  # b\n", "test_foo.py", node_class)
        subject = PythonRefactoring(Path("test_foo.py"), node_class=node_class)
        subject.in_memory = True

        subject.replace_stmt("f($$x)", "g($$x)")

        assert_that(subject.apply_to_string(), equal_to("# a\ng(1, 2); y = 2  # b\n"))

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="replace_stmt inserts captures as plain text, see #504.")
    @pytest.mark.parametrize("node_class", [PythonRstNode, PythonCstNode])
    @pytest.mark.parametrize(
        ("code", "rewrite", "expected"),
        [
            pytest.param("f(1, 2)\n", ("f($a, $ab)", "g($ab, $a)"), "g(2, 1)\n", id="name-that-starts-with-another-name"),
            pytest.param("f('p ,)')\n", ("f($a)", "g($a)"), "g('p ,)')\n", id="comma-in-a-string"),
            pytest.param(
                "if x:\n    a = 1\n    b = 2\n",
                ("if x:\n    $$b", "if y:\n    $$b"),
                "if y:\n    a = 1\n    b = 2\n",
                id="several-statements",
            ),
        ],
    )
    def test_replace_stmt_keeps_the_code_of_a_capture(
        self,
        mocker: MockerFixture,
        code: str,
        rewrite: tuple[str, str],
        expected: str,
        node_class: type[PythonRstNode | PythonCstNode],
    ) -> None:
        """Verify replace_stmt inserts the code of each capture unchanged in place of its whole placeholder."""
        self._patch_factory(mocker, code, "test_foo.py", node_class)
        subject = PythonRefactoring(Path("test_foo.py"), node_class=node_class)
        subject.in_memory = True

        subject.replace_stmt(*rewrite)

        assert_that(subject.apply_to_string(), equal_to(expected))

    # ------------------------------------------------------------------
    # commit
    # ------------------------------------------------------------------

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="commit writes the file before it parses the new code, see #505.")
    def test_commit_keeps_the_file_when_the_new_code_is_invalid(self, tmp_path: Path) -> None:
        """Verify commit raises a SyntaxError for invalid new code and leaves the file as it was."""
        file = tmp_path / "code.py"
        file.write_text("x = 1\n")
        subject = PythonRefactoring(file)
        subject.replace("x = (", subject.body[0])

        assert_that(calling(subject.commit), raises(SyntaxError))

        assert_that(file.read_text(), equal_to("x = 1\n"))

    # ------------------------------------------------------------------
    # extract_call_arguments()
    # ------------------------------------------------------------------

    def test_extract_call_arguments_positional_only(self, mocker: MockerFixture) -> None:
        """Verify extract_call_arguments returns only positional values for positional-only calls."""
        self._patch_factory(mocker, "fun(1, 'x')")
        subject = PythonRefactoring(Path("test_foo.py"))
        call_node = subject.find_semantic_kind(SemanticKind.CALL)[0]

        positional, keyword = subject.extract_call_arguments(call_node)

        assert_that(positional, equal_to(["1", "'x'"]))
        assert_that(keyword, equal_to({}))

    def test_extract_call_arguments_keyword_only(self, mocker: MockerFixture) -> None:
        """Verify extract_call_arguments returns only keyword values for keyword-only calls."""
        self._patch_factory(mocker, "fun(a=1, b='x')")
        subject = PythonRefactoring(Path("test_foo.py"))
        call_node = subject.find_semantic_kind(SemanticKind.CALL)[0]

        positional, keyword = subject.extract_call_arguments(call_node)

        assert_that(positional, equal_to([]))
        assert_that(keyword, equal_to({"a": "1", "b": "'x'"}))

    def test_extract_call_arguments_mixed(self, mocker: MockerFixture) -> None:
        """Verify extract_call_arguments splits mixed positional and keyword arguments correctly."""
        self._patch_factory(mocker, "fun(1, 2, b='x', c=other)")
        subject = PythonRefactoring(Path("test_foo.py"))
        call_node = subject.find_semantic_kind(SemanticKind.CALL)[0]

        positional, keyword = subject.extract_call_arguments(call_node)

        assert_that(positional, equal_to(["1", "2"]))
        assert_that(keyword, equal_to({"b": "'x'", "c": "other"}))

    def test_extract_call_arguments_accepts_node_inside_call(self, mocker: MockerFixture) -> None:
        """Verify extract_call_arguments works when given a child node nested inside a call."""
        self._patch_factory(mocker, "fun(1, k='v')")
        subject = PythonRefactoring(Path("test_foo.py"))
        call_node = subject.find_semantic_kind(SemanticKind.CALL)[0]
        node_inside_call = call_node.children[0]

        positional, keyword = subject.extract_call_arguments(node_inside_call)

        assert_that(positional, equal_to(["1"]))
        assert_that(keyword, equal_to({"k": "'v'"}))

    def test_extract_call_arguments_walks_parent_chain_to_first_call(self, mocker: MockerFixture) -> None:
        """Verify extract_call_arguments climbs ancestors and uses the first enclosing call node."""
        self._patch_factory(mocker, "outer(inner(1), k=2)")
        subject = PythonRefactoring(Path("test_foo.py"))
        call_nodes = subject.find_semantic_kind(SemanticKind.CALL)
        inner_call = next(call for call in call_nodes if call.signature.startswith("inner("))

        node_below_inner_call = inner_call.children[0]

        positional, keyword = subject.extract_call_arguments(node_below_inner_call)

        assert_that(positional, equal_to(["1"]))
        assert_that(keyword, equal_to({}))

    def test_extract_call_arguments_returns_empty_for_non_call_node(self, mocker: MockerFixture) -> None:
        """Verify extract_call_arguments returns empty positional/keyword results for non-call nodes."""
        self._patch_factory(mocker, "x = 1")
        subject = PythonRefactoring(Path("test_foo.py"))
        assign_node = subject.find_semantic_kind(SemanticKind.ASSIGNMENT)[0]

        positional, keyword = subject.extract_call_arguments(assign_node)

        assert_that(positional, equal_to([]))
        assert_that(keyword, equal_to({}))

    @settings(max_examples=50)
    @given(
        positional_args=st.lists(_EXPR_STRATEGY, max_size=4),
        keyword_args=st.dictionaries(keys=_IDENTIFIER_STRATEGY, values=_EXPR_STRATEGY, max_size=4),
    )
    def test_extract_call_arguments_hypothesis_roundtrip(self, positional_args, keyword_args) -> None:
        """Property: extraction round-trips generated positional and keyword call arguments."""
        rendered_kwargs = [f"{name}={value}" for name, value in keyword_args.items()]
        source = f"fun({', '.join([*positional_args, *rendered_kwargs])})"

        code = textwrap.dedent(source)
        with patch(
            "renaissance.integrations.python.ast.factory.PythonFactory.create",
            return_value=PythonRstNode.load_from_text(code, "test_foo.py"),
        ):
            subject = PythonRefactoring(Path("test_foo.py"))
        call_node = subject.find_semantic_kind(SemanticKind.CALL)[0]

        positional, keyword_result = subject.extract_call_arguments(call_node)

        assert_that(positional, equal_to(positional_args))
        assert_that(keyword_result, equal_to(keyword_args))

    # ------------------------------------------------------------------
    # class_declares_base() / class_base_arguments()
    # ------------------------------------------------------------------

    def test_class_base_arguments_returns_declared_bases(self, mocker: MockerFixture) -> None:
        """Verify class_base_arguments returns all explicitly declared base classes."""
        self._patch_factory(mocker, "class Child(Base1, Base2):\n    pass")
        subject = PythonRefactoring(Path("test_foo.py"))
        class_node = subject.find_semantic_kind(SemanticKind.CLASS)[0]

        bases = subject.class_base_arguments(class_node)

        assert_that(bases, equal_to(["Base1", "Base2"]))

    def test_class_base_arguments_returns_empty_without_bases(self, mocker: MockerFixture) -> None:
        """Verify class_base_arguments returns an empty list for classes without base classes."""
        self._patch_factory(mocker, "class Child:\n    pass")
        subject = PythonRefactoring(Path("test_foo.py"))
        class_node = subject.find_semantic_kind(SemanticKind.CLASS)[0]

        bases = subject.class_base_arguments(class_node)

        assert_that(bases, equal_to([]))

    def test_class_declares_base_checks_base_membership(self, mocker: MockerFixture) -> None:
        """Verify class_declares_base reports whether a requested base class is present."""
        self._patch_factory(mocker, "class Child(Base):\n    pass")
        subject = PythonRefactoring(Path("test_foo.py"))
        class_node = subject.find_semantic_kind(SemanticKind.CLASS)[0]

        assert_that(subject.class_declares_base(class_node, "Base"), equal_to(True))
        assert_that(subject.class_declares_base(class_node, "Other"), equal_to(False))

    def test_class_declares_base_does_not_follow_transitive_inheritance(self, mocker: MockerFixture) -> None:
        """Verify class_declares_base checks only direct bases, not transitive ancestors."""
        self._patch_factory(
            mocker,
            """
            class Top:
                pass

            class Middle(Top):
                pass

            class Bottom(Middle):
                pass
            """,
        )
        subject = PythonRefactoring(Path("test_foo.py"))
        class_nodes = subject.find_semantic_kind(SemanticKind.CLASS)
        bottom_node = next(node for node in class_nodes if node.name == "Bottom")

        assert_that(subject.class_declares_base(bottom_node, "Middle"), equal_to(True))
        assert_that(subject.class_declares_base(bottom_node, "Top"), equal_to(False))

    # ------------------------------------------------------------------
    # process() — skip branch
    # ------------------------------------------------------------------

    def test_process_skips_file_matching_black_list(self, mocker: MockerFixture, capsys) -> None:
        """Verify process() reports a file whose name contains the black list pattern as skipped and does not run the recipe."""
        self._patch_factory(mocker, "pass", ".git/hooks/foo.py")
        run_spy = mocker.patch("renaissance.recipes.type_checking_to_lazy.TypeCheckingToLazy.run")
        PythonRefactoring.process("TypeCheckingToLazy", ".git/hooks/foo.py")
        captured = capsys.readouterr()
        assert_that(captured.out, contains_string("skipping"))
        assert_that(run_spy.call_count, equal_to(0))

    # ------------------------------------------------------------------
    # process() — run branch
    # ------------------------------------------------------------------

    def test_process_runs_refactor_on_matching_file(self, mocker: MockerFixture, capsys) -> None:
        """Verify process() runs the recipe once when the filename contains the white list pattern and not the black list pattern."""
        self._patch_factory(mocker, "pass", "foo.py")
        run_spy = mocker.patch("renaissance.recipes.type_checking_to_lazy.TypeCheckingToLazy.run")
        PythonRefactoring.process("TypeCheckingToLazy", "foo.py")
        captured = capsys.readouterr()
        assert_that(captured.out, contains_string("refactor"))
        assert_that(run_spy.call_count, equal_to(1))

    # ------------------------------------------------------------------
    # has_byte_order_mark property
    # ------------------------------------------------------------------

    @pytest.mark.parametrize(
        ("node_class", "source", "expected"),
        [
            pytest.param(PythonRstNode, "x = 1\n", False, id="rst-without-mark"),
            pytest.param(PythonCstNode, "x = 1\n", False, id="cst-without-mark"),
            pytest.param(PythonCstNode, "\ufeffx = 1\n", True, id="cst-with-mark"),
        ],
    )
    def test_has_byte_order_mark(
        self, tmp_path: Path, node_class: type[PythonRstNode | PythonCstNode], source: str, *, expected: bool
    ) -> None:
        """Verify has_byte_order_mark tells whether the file starts with a mark; the RST backend cannot parse a file that does."""
        file = tmp_path / "code.py"
        file.write_text(source)
        assert_that(PythonRefactoring(file, node_class).has_byte_order_mark, equal_to(expected))

    # ------------------------------------------------------------------
    # body property
    # ------------------------------------------------------------------

    @pytest.mark.parametrize("node_class", [PythonRstNode, PythonCstNode], ids=["rst", "cst"])
    def test_body_returns_module_level_statements(self, mocker: MockerFixture, node_class: type[PythonRstNode | PythonCstNode]) -> None:
        """Verify the body property returns the module's top-level statements, whichever backend parsed the file."""
        self._patch_factory(mocker, "import os\nx = 1\ndef f():\n    return x\n", "test_foo.py", node_class)
        subject = PythonRefactoring(Path("test_foo.py"), node_class=node_class)

        statements: list[str] = [str(statement.signature).strip() for statement in subject.body]

        assert_that(statements, equal_to(["import os", "x = 1", "def f():\n    return x"]))

    @pytest.mark.parametrize("node_class", [PythonRstNode, PythonCstNode], ids=["rst", "cst"])
    def test_recipe_rewrites_with_the_chosen_backend(self, mocker: MockerFixture, node_class: type[PythonRstNode | PythonCstNode]) -> None:
        """Verify a recipe parses with the node class it is given and rewrites through that backend's nodes."""
        self._patch_factory(mocker, "x = 1\ny = 2\n", "test_foo.py", node_class)
        subject = PythonRefactoring(Path("test_foo.py"), node_class=node_class)

        subject.replace("x = 3", subject.body[0], include_whitespace=False, include_comments=False)

        assert_that(cast("PythonFactory", subject.factory).clazz, same_instance(node_class))
        assert_that(subject.apply_to_string(), equal_to("x = 3\ny = 2\n"))
