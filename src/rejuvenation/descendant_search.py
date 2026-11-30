# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Example helper for matching nested (descendant) AST patterns."""

from arpeggio import flatten

from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.syntax_tree import PatternMatch
lazy from renaissance.syntax_tree.ast_node import ASTNode


def find_descendant_match(root: ASTNode, outer_pattern: ASTNode, inner_pattern: ASTNode) -> list[PatternMatch]:
    """AI: Return matches of `inner_pattern` nested within nodes matching `outer_pattern`."""
    return flatten(match_pattern(match.nodes, [inner_pattern]) for match in match_pattern(root.children, [outer_pattern]))
