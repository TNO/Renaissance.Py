# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Utility helpers for converting between source positions and node representations."""

lazy from collections.abc import Sequence


def convert(lines: Sequence[bytes], line_nr: int, col: int) -> int:
    """Return the byte offset of line line_nr, counted from 1, and byte column col in the source split into lines.

    A line past the last one gives 0.
    """
    # TODO(FrancescoPezzella): this counts one byte per line ending, so each CRLF shifts the offsets after it, and it adds up
    #  all preceding lines on every call. In `x = 1\r\ny = x`, the signature of the second statement is `\ny = `.
    #  https://github.com/TNO/Renaissance.Py/issues/488
    if line_nr > len(lines):
        return 0
    return sum(len(lines[i]) + 1 for i in range(line_nr - 1)) + col


def to_str(node) -> str:
    """AI: Return the node's signature if it has one, otherwise its string representation."""
    if hasattr(node, "signature"):
        return node.signature
    return str(node)
