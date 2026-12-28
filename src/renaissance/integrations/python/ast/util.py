# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Utility helpers for source positions, node representations and the names a node binds."""

lazy from collections.abc import Sequence


def convert(line_starts: Sequence[int], line_nr: int, col: int) -> int:
    """Return the byte offset of line line_nr, counted from 1, and byte column col.

    The line_starts are the byte offsets where each line begins, followed by the length of the source. Line 0, of a
    node without a position, counts as the first line. A line past the last one gives 0.
    """
    if line_nr >= len(line_starts):
        return 0
    return line_starts[max(line_nr - 1, 0)] + col


def to_str(node) -> str:
    """AI: Return the node's signature if it has one, otherwise its string representation."""
    if hasattr(node, "signature"):
        return node.signature
    return str(node)
