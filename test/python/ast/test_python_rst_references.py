# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for PythonRstNode.references and referenced_by, resolved with the scopes of the Python integration."""

import re

import pytest
from hamcrest import assert_that, contains_exactly, equal_to, same_instance

from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.utils.ast_utils import traverse

NAME = "_T"
TYPE_PARAMETER_IN_FUNCTION = "def f[_T](x: _T) -> _T: ...\n"
SHADOWED_TYPE_PARAMETER = "def f[_T](x: _T) -> _T:\n    def g[_T](y: _T) -> _T: ...\n"
PARAMETER_AND_MODULE_LEVEL = "_T = 1\n\ndef f(_T):\n    return _T\n\nprint(_T)\n"


def _occurrences(code: str) -> list[int]:
    """Return the byte offset of every occurrence of NAME in code, in order."""
    return [match.start() for match in re.finditer(NAME.encode(), code.encode())]


def _node_at(root: PythonRstNode, offset: int) -> PythonRstNode:
    """Return the innermost Name or Constant node of root whose source text contains the byte offset."""
    containing = [
        node for node in traverse(root) if node.parser_kind in {"Name", "Constant"} and node.offset <= offset < node.offset + node.length
    ]
    return min(containing, key=lambda node: node.length)


class TestPythonRstReferences:
    """References between a binding of NAME and its uses, within the scopes Python defines."""

    @pytest.mark.parametrize(
        ("code", "binding", "uses"),
        [
            pytest.param("def f(_T):\n    return 1\n", 0, [], id="unused"),
            pytest.param("def f(_T):\n    return _T\n", 0, [1], id="parameter"),
            pytest.param("def f():\n    _T = 1\n    return _T\n", 0, [1], id="local_variable"),
            pytest.param("def _T(): ...\n\n_T()\n", 0, [1], id="function_call"),
            pytest.param("class _T: ...\n\nclass A(_T): ...\n", 0, [1], id="class_base"),
            pytest.param("def _T(f): ...\n\n@_T\ndef g(): ...\n", 0, [1], id="decorator"),
            pytest.param(PARAMETER_AND_MODULE_LEVEL, 0, [3], id="module_level"),
            pytest.param(PARAMETER_AND_MODULE_LEVEL, 1, [2], id="parameter_hides_module_level"),
            pytest.param("def f(_T):\n    def g():\n        return _T\n    return g\n", 0, [1], id="closure"),
            pytest.param(TYPE_PARAMETER_IN_FUNCTION, 0, [1, 2], id="type_parameter_of_function"),
            pytest.param("class C[_T]:\n    x: _T\n", 0, [1], id="type_parameter_of_class"),
            pytest.param("type A[_T] = list[_T]\n", 0, [1], id="type_parameter_of_type_alias"),
            pytest.param("def f[_T: int](x: _T) -> _T: ...\n", 0, [1, 2], id="type_parameter_with_bound"),
            pytest.param(SHADOWED_TYPE_PARAMETER, 0, [1, 2], id="outer_type_parameter"),
            pytest.param(SHADOWED_TYPE_PARAMETER, 3, [4, 5], id="shadowing_type_parameter"),
            pytest.param('def f[_T](x: "list[_T]") -> _T: ...\n', 0, [1, 2], id="string_annotation"),
            pytest.param('def f[_T](x: "" "_T") -> _T: ...\n', 0, [1, 2], id="concatenated_string_annotation"),
            pytest.param('s = "é"\n\n' + TYPE_PARAMETER_IN_FUNCTION, 0, [1, 2], id="non_ascii_before"),
            pytest.param("x = 1\r\n\r\n" + TYPE_PARAMETER_IN_FUNCTION, 0, [1, 2], id="crlf_before"),
        ],
    )
    def test_binding_and_uses_point_at_each_other(self, code: str, binding: int, uses: list[int]) -> None:
        """The uses of the binding at occurrence binding of NAME are the nodes at occurrences uses, each referencing it.

        A use inside a string annotation is the whole string.
        """
        root = PythonRstNode.load_from_text(code, "refs.py")
        offsets = _occurrences(code)
        declared = _node_at(root, offsets[binding])
        expected_uses = [_node_at(root, offsets[use]) for use in uses]

        references = declared.referenced_by

        assert_that([reference.node for reference in references], contains_exactly(*map(same_instance, expected_uses)))
        for reference in references:
            assert_that(reference.ref_kind, equal_to("use"))
            definitions = reference.node.references
            assert_that([definition.node for definition in definitions], contains_exactly(same_instance(declared)))
            assert_that([definition.ref_kind for definition in definitions], equal_to(["definition"]))

    def test_builtin_has_no_definition(self) -> None:
        """A use of a builtin references nothing, since no node of the file defines it."""
        root = PythonRstNode.load_from_text("print(1)\n", "refs.py")
        builtin = _node_at(root, 0)

        assert_that(builtin.references, equal_to([]))

    # TODO(FrancescoPezzella): make an import the definition of the name it binds, as `import _T` is for `_T.x`.
    #  https://github.com/TNO/Renaissance.Py/issues/527
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="ast has no Name node for the name that an import binds.")
    @pytest.mark.parametrize(
        "statement",
        [
            pytest.param("import _T", id="import"),
            pytest.param("import typing as _T", id="import_as"),
            pytest.param("from typing import _T", id="from_import"),
        ],
    )
    def test_import_is_the_definition_of_its_name(self, statement: str) -> None:
        """A use of an imported name references the import statement."""
        root = PythonRstNode.load_from_text(f"{statement}\n_T\n", "refs.py")
        use = _node_at(root, len(statement) + 1)

        assert_that([definition.node for definition in use.references], contains_exactly(same_instance(root.children[0])))
