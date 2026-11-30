# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Util functions for equivalence class testing of NodeProtocol nodes."""

import itertools
from collections.abc import Callable, Sequence

import pytest
from hamcrest import assert_that, equal_to
lazy from _pytest.mark.structures import ParameterSet

from renaissance.syntax_tree.match_finder import is_match
from renaissance.syntax_tree.node_protocol import NodeProtocol


def escape_new_lines(txt: str) -> str:
    """Escape new line characters in a string."""
    return txt.replace("\n", "\\n")


def make_parametersets_of_equivalence_classes(
    info: str,
    parse: Callable[[str], NodeProtocol | Sequence[NodeProtocol]],
    equiv_classes: Sequence[Sequence[str]],
) -> list[ParameterSet]:
    """Expand equivalence classes into independent test cases.

    Generates:
      - expect_equal=True for all pairs within each class (combinations)
      - expect_equal=False for all pairs across different classes (cartesian products)
    """
    # make data structure of indices and parsed strings
    data = list(
        enumerate([[(ti, txt, parse(txt)) for ti, txt in enumerate(equiv_class)] for equiv_class in equiv_classes]),
    )

    # make parameters for tests
    params: list[ParameterSet] = []
    # Within-class: all combinations must be equivalent
    for ci, cls in data:
        for (ai, at, ap), (bi, bt, bp) in itertools.combinations(cls, 2):
            params.append(
                pytest.param(
                    ap,
                    bp,
                    True,
                    id=f'{info} - c[{ci}][{ai}] eq c[{ci}][{bi}] : "{escape_new_lines(at)}" == "{escape_new_lines(bt)}"',
                ),
            )

    # Across-classes: all cross-products must be not equivalent
    for (ci, cls_i), (cj, cls_j) in itertools.combinations(data, 2):
        for (ai, at, ap), (bj, bt, bp) in itertools.product(cls_i, cls_j):
            params.append(
                pytest.param(
                    ap,
                    bp,
                    False,
                    id=f'{info} - c[{ci}][{ai}] ne c[{cj}][{bj}] : "{escape_new_lines(at)}" != "{escape_new_lines(bt)}"',
                ),
            )

    return params


def assert_pair_equivalence(
    a: NodeProtocol | Sequence[NodeProtocol],
    b: NodeProtocol | Sequence[NodeProtocol],
    expected: bool,
) -> None:
    """Assert the expected (in)equivalence of a pair of nodes (NodeProtocol or Sequence thereof)."""
    match (a, b):
        case (Sequence(), Sequence()):
            la = list(a)
            lb = list(b)
            actual = (len(la) == len(lb)) and all(is_match(ea, eb) for ea, eb in zip(la, lb, strict=True))
            assert_that(actual, equal_to(expected), f"matching {a} and {b} doesn't result in {expected}.")
        case (NodeProtocol(), NodeProtocol()):
            assert_that(is_match(a, b), equal_to(expected), f"matching {a} and {b} doesn't result in {expected}.")
        case _:
            assert_that(False, equal_to(expected), f"matching {a} and {b} doesn't result in {expected}.")
