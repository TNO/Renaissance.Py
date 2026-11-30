# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Shared Python AST factory fixtures used across the python.ast test suite."""

import ast
from itertools import product

import pytest

from renaissance.parser_bindings.python.ast.factory import PythonFactory
from renaissance.parser_bindings.python.ast.rst_node import PythonRstNode
from renaissance.parser_bindings.python.libcst import PythonCstNode
from renaissance.parser_bindings.tree_sitter import LSTNode

CST_PATTERNS_UNSUPPORTED = pytest.mark.xfail(
    raises=NotImplementedError,
    strict=True,
    reason="PythonPatternFactory does not support PythonCstNode, see #400",
)


class Factories:
    """Shared list of (name, PythonFactory) pairs for each Python node backend, plus helpers to expand test parameters across them."""

    # add factories here to test different ASTNode implementations
    node_types = [
        ("ast", ast.AST),
        ("cst", PythonCstNode),
        ("lst", LSTNode),
        ("rst", PythonRstNode),
    ]
    factories = [(name_type[0], PythonFactory(name_type[1])) for name_type in node_types]

    @staticmethod
    def extend(test_parameters: list[tuple]) -> list[tuple]:
        """AI: Expand test parameter tuples with a factory-name-prefixed label for each registered node backend."""
        result = [
            (str(factory[0]) + " " + str(pars[0]), factory[1], *pars) for factory, pars in product(Factories.factories, test_parameters)
        ]
        return result

    @staticmethod
    def extend_for_patterns(test_parameters: list[tuple[object, ...]]) -> list[object]:
        """Expand test parameters like extend, marking each PythonCstNode case with CST_PATTERNS_UNSUPPORTED."""
        cases: list[object] = []
        for name, factory in Factories.factories:
            for parameters in test_parameters:
                case = (f"{name} {parameters[0]}", factory, *parameters)
                if factory.clazz is PythonCstNode:
                    cases.append(pytest.param(*case, marks=CST_PATTERNS_UNSUPPORTED))
                else:
                    cases.append(case)
        return cases
