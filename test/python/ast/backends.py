# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The two Python backends that patterns run on, and a search with a pattern on one of them."""

lazy from collections.abc import Sequence

import pytest

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.syntax_tree.match_finder import PatternMatch

type PythonNodeType = type[PythonRstNode | PythonCstNode]

NODE_TYPES: tuple[PythonNodeType, ...] = (PythonRstNode, PythonCstNode)

on_both_backends = pytest.mark.parametrize("node_type", NODE_TYPES)


def find_matches(node_type: PythonNodeType, pattern: str, code: str) -> Sequence[PatternMatch]:
    """Return the matches of pattern in the statements of code, both parsed into nodes of node_type."""
    patterns = PythonPatternFactory(PythonFactory(node_type)).create_statements(pattern)
    return match_pattern(node_type.load_from_text(code).children, patterns)


def captured_code(match: PatternMatch) -> dict[str, list[str]]:
    """Return the code that each placeholder captures in match."""
    # On ast, a name such as `$k` in `f($k=1)` is captured as plain text: https://github.com/TNO/Renaissance.Py/issues/387
    return {name: [node if isinstance(node, str) else node.signature for node in nodes] for name, nodes in match.expansions.items()}
