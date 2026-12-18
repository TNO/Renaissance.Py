# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the tree-sitter-based code graph extractors."""

from unittest.mock import MagicMock, patch

import pytest
import tree_sitter_cpp
import tree_sitter_java
from hamcrest import assert_that, equal_to, has_item, instance_of, not_
lazy import networkx as nx
lazy from pytest_mock import MockerFixture

from renaissance.integrations.tree_sitter.extractor import (
    BaseCodeGraphExtractor,
    CppCodeGraphExtractor,
    JavaCodeGraphExtractor,
)
from renaissance.syntax_tree.semantic_kind import SemanticKind

# ---------------------------------------------------------------------------
# BaseCodeGraphExtractor
# ---------------------------------------------------------------------------


def make_lst_node(kind, signature, name=None):
    """AI: Build a mock LST node with the given semantic kind, signature, and optional name property."""
    node = MagicMock()
    node.semantic_kind = kind
    node.signature = signature
    node.properties = {"name": name} if name else {}
    return node


# TODO(FrancescoPezzella): extractor.py binds TreeSitterAdapter at import, so patching it in the adapter module has
#  no effect: `BaseCodeGraphExtractor("cpp", tree_sitter_cpp).adapter` is a real adapter inside that patch.
#  https://github.com/TNO/Renaissance.Py/issues/351
class TestBaseCodeGraphExtractor:
    """AI: Tests the shared BaseCodeGraphExtractor behavior (abstract hook, file iteration, graph saving)."""

    def test_is_abstract(self) -> None:
        """AI: Verify _process_file raises NotImplementedError on the base extractor."""
        with patch("renaissance.integrations.tree_sitter.adapter.TreeSitterAdapter"):
            extractor = BaseCodeGraphExtractor.__new__(BaseCodeGraphExtractor)
            extractor.graph = MagicMock()
            with pytest.raises(NotImplementedError):
                extractor._process_file("file.cpp", MagicMock())

    def test_extract_calls_process_file_for_each_file(self, mocker: MockerFixture, tmp_path) -> None:
        """AI: Verify extract() calls _process_file once per input file."""
        f1 = tmp_path / "a.cpp"
        f1.write_text("int x = 1;")
        f2 = tmp_path / "b.cpp"
        f2.write_text("int y = 2;")

        with patch("renaissance.integrations.tree_sitter.adapter.TreeSitterAdapter") as mock_adapter_cls:
            mock_adapter = mock_adapter_cls.return_value
            mock_adapter.parse_code.return_value = MagicMock()
            mock_adapter.to_lst.return_value = self.make_lst([])

            extractor = BaseCodeGraphExtractor("cpp", tree_sitter_cpp)
            spy = mocker.patch.object(extractor, "_process_file")

            extractor.extract([str(f1), str(f2)])

            assert_that(spy.call_count, equal_to(2))

    def test_extract_skips_file_on_error(self, tmp_path) -> None:
        """AI: Verify extract() skips a file whose parsing raises an error without propagating it."""
        with patch("renaissance.integrations.tree_sitter.adapter.TreeSitterAdapter") as mock_adapter_cls:
            mock_adapter = mock_adapter_cls.return_value
            mock_adapter.parse_code.side_effect = RuntimeError("parse error")

            extractor = BaseCodeGraphExtractor("cpp", tree_sitter_cpp)
            # Should not raise
            extractor.extract([str(tmp_path / "nonexistent.cpp")])

    def test_save_graph_writes_file(self, tmp_path, mocker: MockerFixture) -> None:
        """AI: Verify save_graph writes the graph to a graphml file."""
        with patch("renaissance.integrations.tree_sitter.adapter.TreeSitterAdapter"):
            extractor = BaseCodeGraphExtractor("cpp", tree_sitter_cpp)
            mock_write = mocker.patch("renaissance.integrations.tree_sitter.extractor.nx.write_graphml")
            mocker.patch("renaissance.integrations.tree_sitter.extractor.GRAPHML_DIR", str(tmp_path))

            extractor.save_graph("test.graphml")

            mock_write.assert_called_once()

    def test_constructor_creates_directed_graph(self) -> None:
        """AI: Verify the extractor constructor initializes a directed graph."""
        with patch("renaissance.integrations.tree_sitter.adapter.TreeSitterAdapter"):
            extractor = BaseCodeGraphExtractor("cpp", tree_sitter_cpp)
            assert_that(extractor.graph, instance_of(nx.DiGraph))

    @staticmethod
    def make_lst(nodes) -> MagicMock:
        """AI: Build a mock LST whose traverse() returns the given nodes."""
        lst = MagicMock()
        lst.traverse.return_value = nodes
        return lst


# ---------------------------------------------------------------------------
# JavaCodeGraphExtractor
# ---------------------------------------------------------------------------


class TestJavaCodeGraphExtractor(TestBaseCodeGraphExtractor):
    """AI: Tests extracting a code graph from Java tree-sitter nodes."""

    @staticmethod
    def _make_extractor() -> JavaCodeGraphExtractor:
        with patch("renaissance.integrations.tree_sitter.adapter.TreeSitterAdapter"):
            return JavaCodeGraphExtractor("java", tree_sitter_java)

    def test_adds_file_and_folder_nodes(self) -> None:
        """AI: Verify processing a Java file adds file and folder nodes to the graph."""
        extractor = self._make_extractor()
        lst = self.make_lst([])

        extractor._process_file("/project/src/Main.java", lst)

        assert_that(extractor.graph.nodes, has_item("/project/src/Main.java"))
        assert_that(extractor.graph.nodes, has_item("/project/src"))

    def test_adds_method_node_for_method_declaration(self) -> None:
        """AI: Verify a Java method declaration adds a method node to the graph."""
        extractor = self._make_extractor()
        method_node = make_lst_node(SemanticKind.FUNCTION, "void doSomething(){}", name="doSomething")
        lst = self.make_lst([method_node])

        extractor._process_file("/src/Main.java", lst)

        assert_that(extractor.graph.nodes, has_item("doSomething"))
        assert_that(extractor.graph.nodes["doSomething"]["type"], equal_to("method"))

    def test_method_node_uses_default_name_when_missing(self) -> None:
        """AI: Verify a Java method node falls back to a default name when the name property is missing."""
        extractor = self._make_extractor()
        method_node = make_lst_node(SemanticKind.FUNCTION, "void doSomething(){}")
        method_node.properties = {}
        lst = self.make_lst([method_node])

        extractor._process_file("/src/Main.java", lst)

        assert_that(extractor.graph.nodes, has_item("method"))

    def test_adds_defines_edge_for_method(self) -> None:
        """AI: Verify a Java method declaration adds a defines edge from the file to the method."""
        extractor = self._make_extractor()
        method_node = make_lst_node(SemanticKind.FUNCTION, "void doSomething()", name="doSomething")
        lst = self.make_lst([method_node])

        extractor._process_file("/src/Main.java", lst)

        assert_that(extractor.graph.has_edge("/src/Main.java", "doSomething"), equal_to(True))
        assert_that(extractor.graph.edges["/src/Main.java", "doSomething"]["type"], equal_to("defines"))

    def test_adds_method_invocation_node(self) -> None:
        """AI: Verify a Java method invocation adds a method-target node to the graph."""
        extractor = self._make_extractor()
        invocation_node = make_lst_node(SemanticKind.CALL, "obj.doSomething(arg)")
        lst = self.make_lst([invocation_node])

        extractor._process_file("/src/Main.java", lst)

        assert_that(extractor.graph.nodes, has_item("obj.doSomething"))
        assert_that(extractor.graph.nodes["obj.doSomething"]["type"], equal_to("method_target"))

    def test_adds_calls_edge_for_invocation(self) -> None:
        """AI: Verify a Java method invocation adds a calls edge from the file to the method target."""
        extractor = self._make_extractor()
        invocation_node = make_lst_node(SemanticKind.CALL, "obj.doSomething(arg)")
        lst = self.make_lst([invocation_node])

        extractor._process_file("/src/Main.java", lst)

        assert_that(extractor.graph.has_edge("/src/Main.java", "obj.doSomething"), equal_to(True))
        assert_that(extractor.graph.edges["/src/Main.java", "obj.doSomething"]["type"], equal_to("calls"))


# ---------------------------------------------------------------------------
# CppCodeGraphExtractor
# ---------------------------------------------------------------------------


class TestCppCodeGraphExtractor(TestBaseCodeGraphExtractor):
    """AI: Tests extracting a code graph from C++ tree-sitter nodes."""

    @staticmethod
    def _make_extractor() -> CppCodeGraphExtractor:
        with patch("renaissance.integrations.tree_sitter.adapter.TreeSitterAdapter"):
            return CppCodeGraphExtractor("cpp", tree_sitter_cpp)

    def test_adds_file_and_folder_nodes(self) -> None:
        """AI: Verify processing a C++ file adds file and folder nodes to the graph."""
        extractor = self._make_extractor()
        lst = self.make_lst([])

        extractor._process_file("/project/src/main.cpp", lst)

        assert_that(extractor.graph.nodes, has_item("/project/src/main.cpp"))
        assert_that(extractor.graph.nodes, has_item("/project/src"))

    def test_adds_function_node_for_function_definition(self) -> None:
        """AI: Verify a C++ function definition adds a function node to the graph."""
        extractor = self._make_extractor()
        func_node = make_lst_node(SemanticKind.FUNCTION, "int main()", name="main")
        lst = self.make_lst([func_node])

        extractor._process_file("/src/main.cpp", lst)

        assert_that(extractor.graph.nodes, has_item("main"))
        assert_that(extractor.graph.nodes["main"]["type"], equal_to("function"))

    def test_function_node_uses_default_name_when_missing(self) -> None:
        """AI: Verify a C++ function node falls back to a default name when the name property is missing."""
        extractor = self._make_extractor()
        func_node = make_lst_node(SemanticKind.FUNCTION, "int main()")
        func_node.properties = {}
        lst = self.make_lst([func_node])

        extractor._process_file("/src/main.cpp", lst)

        assert_that(extractor.graph.nodes, has_item("func"))

    def test_adds_defines_edge_for_function(self) -> None:
        """AI: Verify a C++ function definition adds a defines edge from the file to the function."""
        extractor = self._make_extractor()
        func_node = make_lst_node(SemanticKind.FUNCTION, "int main()", name="main")
        lst = self.make_lst([func_node])

        extractor._process_file("/src/main.cpp", lst)

        assert_that(extractor.graph.has_edge("/src/main.cpp", "main"), equal_to(True))
        assert_that(extractor.graph.edges["/src/main.cpp", "main"]["type"], equal_to("defines"))

    def test_adds_call_expression_node(self) -> None:
        """AI: Verify a C++ call expression adds a call-target node to the graph."""
        extractor = self._make_extractor()
        call_node = make_lst_node(SemanticKind.CALL, "printf(fmt)")
        lst = self.make_lst([call_node])

        extractor._process_file("/src/main.cpp", lst)

        assert_that(extractor.graph.nodes, has_item("printf"))
        assert_that(extractor.graph.nodes["printf"]["type"], equal_to("call_target"))

    def test_adds_calls_edge_for_call_expression(self) -> None:
        """AI: Verify a C++ call expression adds a calls edge from the file to the call target."""
        extractor = self._make_extractor()
        call_node = make_lst_node(SemanticKind.CALL, "printf(fmt)")
        lst = self.make_lst([call_node])

        extractor._process_file("/src/main.cpp", lst)

        assert_that(extractor.graph.has_edge("/src/main.cpp", "printf"), equal_to(True))
        assert_that(extractor.graph.edges["/src/main.cpp", "printf"]["type"], equal_to("calls"))

    def test_ignores_unrelated_node_kinds(self) -> None:
        """AI: Verify unrelated C++ node kinds are not added to the graph."""
        extractor = self._make_extractor()
        other_node = make_lst_node(SemanticKind.COMMENT, "// a comment")
        lst = self.make_lst([other_node])

        extractor._process_file("/src/main.cpp", lst)

        assert_that(extractor.graph.nodes, not_(has_item("// a comment")))
