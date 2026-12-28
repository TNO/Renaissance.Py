# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Pattern matching engine that finds AST nodes matching a given pattern."""

from typing import Any
lazy from collections.abc import Iterable, Mapping, Sequence

from renaissance.syntax_tree.node_comparer import NodeComparer
from renaissance.syntax_tree.node_protocol import NodeProtocol
from renaissance.syntax_tree.pattern_kind import PatternKind
from renaissance.syntax_tree.semantic_kind import SemanticKind
from renaissance.utils.ast_utils import use_dollar

MIS_MATCH = -12
INCOMPLETE_MATCH = -11
_TOP_LEVEL_KINDS = {"Module", "TRANSLATION_UNIT"}
_COMPARES_EVERYTHING = NodeComparer(
    is_relevant_property=lambda _name: True,
    is_relevant_node=lambda _node: True,
)


def pattern_kind(node: NodeProtocol) -> PatternKind | None:
    """AI: Return the pattern kind (MATCH_ONE/MATCH_ALL) of a pattern placeholder node, or None if not one."""
    value = getattr(node, "pattern_kind", None)
    if value is not None:
        return value
    if node.parser_kind in {"MatchOne", "_MatchOne__"}:
        return PatternKind.MATCH_ONE
    if node.parser_kind in {"MatchAll", "_MatchAll__"}:
        return PatternKind.MATCH_ALL
    return None


def node_kinds_match(source: NodeProtocol, pattern: NodeProtocol) -> bool:
    """AI: Return True if source and pattern nodes have the same semantic kind (or parser kind as fallback)."""
    if (
        source.semantic_kind is not None
        and pattern.semantic_kind is not None
        and source.semantic_kind is not SemanticKind.NODE
        and pattern.semantic_kind is not SemanticKind.NODE
    ):
        return source.semantic_kind == pattern.semantic_kind
    return source.parser_kind == pattern.parser_kind


class Variant:
    """AI: Track one candidate pattern-match state (bound expansions, greedy position) during matching."""

    def __init__(
        self,
        index: int,
        exp: dict[str, Sequence[NodeProtocol]],
        greedy: str | None,
        expansion_start: int,
        end_index: int = INCOMPLETE_MATCH,
    ) -> None:
        """AI: Track one candidate pattern-match state (bound expansions, greedy position) during matching."""
        self.exp: dict[str, Sequence[NodeProtocol]] = exp
        self.index: int = index
        self.greedy: str | None = greedy
        self.end_index: int = end_index
        self.expansion_start: int = expansion_start

    def reset_greedy(self) -> None:
        """AI: Clear the current greedy-expansion tracking state."""
        self.greedy = None
        self.expansion_start = -1

    def close_greedy(self, key: str, nodes: Sequence[NodeProtocol], start: int, end: int) -> None:
        """Store a completed greedy expansion and reset greedy state."""
        value = nodes[start:end]
        self.exp[key] = value
        self.reset_greedy()

    def fork(self) -> Variant:
        """Return a copy of this variant at the same position (for backtracking)."""
        return Variant(self.index, self.exp.copy(), self.greedy, self.expansion_start)


class PatternMatch:
    """AI: Represent a successful match of a pattern against a sequence of AST nodes."""

    def __init__(self, nodes: Sequence[NodeProtocol], expansions, patterns: Sequence[NodeProtocol]) -> None:
        """AI: Represent a successful match of a pattern against a sequence of AST nodes."""
        self.nodes: Sequence[NodeProtocol] = nodes
        self.expansions = expansions
        self.patterns: Sequence[NodeProtocol] = patterns

    def __str__(self) -> str:
        """AI: Return the newline-joined signatures of the matched nodes."""
        return "\n".join(node.signature for node in self.nodes)

    @property
    def signature(self) -> str:
        """AI: Return the newline-joined signatures of the matched nodes."""
        return str(self)

    def __getitem__(self, key: str) -> str:
        """AI: Return the newline-joined expansion text for the given placeholder key."""
        return "\n".join(node.signature if isinstance(node, NodeProtocol) else node for node in self.expansions[key])

    def match_referenced_by(self, patterns: Iterable[Sequence[NodeProtocol]], recursive: bool = True) -> Sequence[PatternMatch]:
        """AI: Return matches of patterns against the nodes that reference this match's nodes."""
        return self._match_relations("referenced_by", patterns, recursive)

    def match_references(self, patterns: Iterable[Sequence[NodeProtocol]], recursive: bool = True) -> Sequence[PatternMatch]:
        """AI: Return matches of patterns against the nodes that this match's nodes reference."""
        return self._match_relations("references", patterns, recursive)

    def _match_relations(self, attr: str, patterns: Iterable[Sequence[NodeProtocol]], recursive: bool) -> list[PatternMatch]:
        return [
            m
            for node in self.nodes
            for ref in getattr(node, attr)
            for pattern in patterns
            for m in MatchFinder.match_pattern([ref.node], pattern, recursive)
        ]

    def offset_of(self, key: str) -> int:
        """AI: Return the source offset of the first node bound to the given expansion key."""
        return self.expansions[key][0].offset

    def length_of(self, key: str) -> int:
        """AI: Return the total source span length covered by the nodes bound to the given expansion key."""
        return self.expansions[key][-1].offset + self.expansions[key][-1].length - self.expansions[key][0].offset


def _equals_bound(src: NodeProtocol, bound: object, pattern: NodeProtocol) -> bool:
    """Return whether src equals bound, the node or property value that a placeholder of pattern was bound to before.

    The NodeComparer of pattern compares two nodes, if pattern has one; otherwise == compares them.
    """
    comparer = getattr(pattern, "comparer", None)
    if isinstance(comparer, NodeComparer) and isinstance(bound, NodeProtocol):
        return comparer.are_nodes_equal(src, bound)
    return src == bound


def _equal_captures(first: Sequence[NodeProtocol], second: Sequence[NodeProtocol], pattern: NodeProtocol) -> bool:
    """Return whether two captures of the same `$$` placeholder of pattern hold equally many, pairwise equal nodes."""
    return len(first) == len(second) and all(_equals_bound(mine, other, pattern) for mine, other in zip(first, second, strict=True))


def _resolve_match_one(pattern: NodeProtocol, src: NodeProtocol, expansions: dict) -> bool:
    """Bind src to the MATCH_ONE placeholder pattern, or return whether src equals the code it is already bound to.

    A pattern with an `accepts` method decides which nodes its placeholder may stand for.
    """
    accepts = getattr(pattern, "accepts", None)
    if accepts is not None and not accepts(src):
        return False
    if pattern.name in expansions:
        return _equals_bound(src, expansions[pattern.name][0], pattern)
    expansions[pattern.name] = [src]
    return True


def is_match_tree(src: Sequence | None, cmp: Sequence | None, expansions=None) -> bool:
    """AI: Return True if the entire src sequence matches the cmp pattern sequence."""
    return find_in_list(src, cmp, expansions, 0) == len(src) - 1


def variant_in_match_stmt(src: NodeProtocol, cmp: NodeProtocol, expansions) -> list[Variant]:
    """Return the list of matching Variants of a single src node against a single cmp pattern node.

    The NodeComparer of cmp decides which properties and children are compared; without one, all of them are.
    """
    if pattern_kind(cmp) is PatternKind.MATCH_ONE and cmp.name:
        matched = _resolve_match_one(cmp, src, expansions)
        return [Variant(0, expansions, None, 0, 0)] if matched else []
    comparer = getattr(cmp, "comparer", None) or _COMPARES_EVERYTHING
    if is_match_dict(comparer.relevant_properties(src), comparer.relevant_properties(cmp), expansions) and node_kinds_match(src, cmp):
        src_children = comparer.relevant_children(src)
        cmp_children = comparer.relevant_children(cmp)
        if not cmp_children and src_children:
            return []
        variants = find_variants(src_children, cmp_children, expansions)
        return [v for v in variants if v.end_index == len(src_children) - 1]
    return []


def _advance_match_all(
    variant: Variant,
    cmp: Sequence[NodeProtocol],
    src: Sequence[NodeProtocol],
    i: int,
    new_variants: list[Variant],
) -> None:
    """Advance variant.index past consecutive MATCH_ALL pattern nodes, forking new_variants as needed."""
    while pattern_kind(cmp[variant.index]) is PatternKind.MATCH_ALL:
        current_name = cmp[variant.index].name
        if variant.expansion_start == -1:
            variant.expansion_start = i
            variant.greedy = current_name
        elif current_name != variant.greedy and variant.greedy not in variant.exp:
            new_variants.append(variant.fork())
            variant.close_greedy(variant.greedy, src, variant.expansion_start, i)
            variant.greedy = current_name
            variant.expansion_start = i
        else:
            break
        has_next = (variant.index + 1) < len(cmp)
        not_yet_expanded = current_name not in variant.exp or variant.exp[current_name] == []
        if has_next and not_yet_expanded:
            variant.index += 1
        else:
            break


def _apply_child_match(
    variant: Variant,
    child_variants: list[Variant],
    cmp: Sequence[NodeProtocol],
    src: Sequence[NodeProtocol],
    i: int,
    new_variants: list[Variant],
) -> None:
    """Apply a successful child match, forking if there are multiple child variants."""
    greedy = variant.greedy
    if greedy is not None and variant.expansion_start != -1 and greedy not in variant.exp:
        new_variants.append(variant.fork())
        captured = src[variant.expansion_start : i]
        # The child can hold the same placeholder, which must then stand for equal code.
        child_variants = [v for v in child_variants if _equal_captures(captured, v.exp.get(greedy, captured), cmp[variant.index])]
        for child_variant in child_variants:
            child_variant.exp[greedy] = captured
        variant.reset_greedy()
        if not child_variants:
            variant.end_index = MIS_MATCH
            return
    if len(child_variants) > 1:
        new_variants.extend(Variant(variant.index + 1, v.exp, variant.greedy, variant.expansion_start) for v in child_variants)
        variant.end_index = MIS_MATCH
    else:
        variant.exp = child_variants[0].exp
        variant.index += 1
        reached_end = i == len(src) - 1 and variant.index == len(cmp)
        if reached_end:
            variant.end_index = len(src) - 1


def _advance_greedy(variant: Variant, cmp: Sequence[NodeProtocol], src: Sequence[NodeProtocol], i: int) -> None:
    """Accumulate or verify greedy expansion for the current source node."""
    exp_for_key = variant.exp.get(cmp[variant.index].name)
    exp_index = i - variant.expansion_start
    if exp_for_key is None:
        at_last_src_node = i == len(src) - 1
        greedy_matches_pattern = variant.greedy == cmp[variant.index].name
        if at_last_src_node and greedy_matches_pattern:
            variant.close_greedy(variant.greedy, src, variant.expansion_start, i + 1)
            variant.end_index = i
            variant.index += 1
    elif exp_index < len(exp_for_key):
        src_node_matches = _equals_bound(src[i], exp_for_key[exp_index], cmp[variant.index])
        expansion_complete = exp_index == len(exp_for_key) - 1
        if not src_node_matches:
            variant.end_index = MIS_MATCH
        elif expansion_complete:
            variant.reset_greedy()
            variant.index += 1
    else:
        variant.reset_greedy()
        variant.index += 1


def find_variants(src: Sequence[NodeProtocol], cmp: Sequence[NodeProtocol] | None, expansion=None, start: int = 0) -> list[Variant]:
    """AI: Compute all candidate Variant matches of the cmp pattern sequence against the src node sequence."""
    if expansion is None:
        expansion = {}
    if cmp is None:
        return []
    i = start
    variants = [Variant(0, expansion, None, -1)]
    while i < len(src):
        next_variants: list[Variant] = []
        for variant in variants:
            if variant.end_index is not INCOMPLETE_MATCH:
                next_variants.append(variant)
                continue
            if variant.index == len(cmp):
                variant.end_index = i - 1
                next_variants.append(variant)
                continue
            _advance_match_all(variant, cmp, src, i, next_variants)
            if variant.index == len(cmp):
                next_variants.append(variant)
                continue
            if pattern_kind(cmp[variant.index]) is not PatternKind.MATCH_ALL and (
                # A copy, so that an attempt that is given up leaves none of its captures behind.
                child_variants := variant_in_match_stmt(src[i], cmp[variant.index], variant.exp.copy())
            ):
                _apply_child_match(variant, child_variants, cmp, src, i, next_variants)
            elif variant.greedy:
                _advance_greedy(variant, cmp, src, i)
            else:
                variant.end_index = MIS_MATCH
            if variant.end_index != MIS_MATCH:
                next_variants.append(variant)
        variants = next_variants
        i += 1

    full_match = len(src) - 1
    valid_variants: list[Variant] = []
    for variant in variants:
        if variant.end_index == MIS_MATCH or variant.index < len(cmp) - 1:
            continue
        if variant.index == len(cmp) - 1:
            last_cmp = cmp[variant.index]
            trailing_wildcard = pattern_kind(last_cmp) is PatternKind.MATCH_ALL and last_cmp.name not in variant.exp
            if not trailing_wildcard:
                continue
            key = variant.greedy if variant.expansion_start != -1 else last_cmp.name
            variant.close_greedy(key, src, variant.expansion_start, -1 if variant.expansion_start != -1 else variant.expansion_start)
        elif variant.index == len(cmp):
            greedy_unresolved = variant.greedy and variant.greedy not in variant.exp
            if greedy_unresolved:
                variant.close_greedy(variant.greedy, src, variant.expansion_start, -1)
        if variant.end_index == INCOMPLETE_MATCH:
            variant.end_index = full_match
        valid_variants.append(variant)
    return valid_variants


def find_in_list(src: Sequence[NodeProtocol], cmp: Sequence[NodeProtocol], exp=None, start: int = 0) -> int:
    """AI: Return the end index of the first full match of cmp within src starting at start, or MIS_MATCH if none."""
    if exp is None:
        exp = {}
    variants = find_variants(src, cmp, exp, start)
    if not variants:
        return MIS_MATCH
    exp.update(variants[0].exp)
    # [0] most greedy
    # [-1] least greedy
    return variants[0].end_index


def is_match(src: NodeProtocol, cmp: NodeProtocol, expansions=None) -> bool:
    """AI: Return True if the single src node matches the single cmp pattern node."""
    if expansions is None:
        expansions = {}
    variants = variant_in_match_stmt(src, cmp, expansions.copy())
    if variants:
        expansions.update(variants[0].exp)
    return bool(variants)


def is_match_dict(src: Mapping[str, Any], cmp: Mapping[str, Any], expansions: dict | None = None) -> bool:
    """Return whether every cmp property matches the src property of the same name.

    A placeholder property in cmp binds the src value in expansions, or must equal the value it is already bound to.
    A `$x` placeholder does not match a None value or an absent key.
    """
    if expansions is None:
        expansions = {}

    def match_property(n: str) -> bool:
        c = cmp.get(n)
        s = src.get(n)
        # TODO(FrancescoPezzella): a placeholder matched through a property is captured as text, not as a node.
        #  https://github.com/TNO/Renaissance.Py/issues/387
        if isinstance(c, str) and (key := use_dollar(c)).startswith("$"):
            # TODO(FrancescoPezzella): `except $$e as $$n:` matches `except E:` and binds `$$n` to [None].
            #  https://github.com/TNO/Renaissance.Py/issues/23
            if s is None and not key.startswith("$$"):
                return False
            return s == expansions[key][0] if key in expansions else (expansions.update({key: [s]}) or True)
        return s == c

    return all(match_property(n) for n in src.keys() | cmp.keys())


def match_pattern(
    src_nodes: Sequence[NodeProtocol],
    patterns: Sequence[NodeProtocol],
    recursive: bool = True,
    *,
    contained: bool = False,
) -> Sequence[PatternMatch]:
    """Find all matches of patterns within src_nodes.

    With recursive, the children of a node that does not match are searched too. With contained, the children of
    the matched nodes are searched as well, and each match found there follows the match that contains it.
    """
    found_statements: list[PatternMatch] = []
    to_do = 0
    while to_do < len(src_nodes):
        found_expansions = {}
        found_position = find_in_list(src_nodes, patterns, found_expansions, to_do)
        if found_position >= 0:
            matched_nodes = src_nodes[to_do : found_position + 1]
            found_statements.append(PatternMatch(matched_nodes, found_expansions, patterns))
            if contained:
                for node in matched_nodes:
                    found_statements.extend(match_pattern(getattr(node, "children", []), patterns, recursive, contained=True))
            to_do = found_position + 1
        else:
            if recursive:
                children = getattr(src_nodes[to_do], "children", [])
                found_statements.extend(match_pattern(children, patterns, recursive, contained=contained))
            to_do += 1
    return found_statements


def find_all(
    src_nodes: Sequence[NodeProtocol],
    *patterns: Sequence[NodeProtocol],
    recursive: bool = True,
    contained: bool = False,
) -> Sequence[PatternMatch]:
    """Find all matches of any of the given patterns within src_nodes."""
    return [m for pattern in patterns for m in match_pattern(src_nodes, pattern, recursive, contained=contained)]


class MatchFinder:
    """AI: Static entry points for finding pattern matches against source AST nodes."""

    @staticmethod
    def find_all(
        src_nodes: Sequence[NodeProtocol],
        *patterns: Sequence[NodeProtocol],
        recursive: bool = True,
        contained: bool = False,
    ) -> Sequence[PatternMatch]:
        """Find all pattern matches in the given source nodes."""
        return find_all(src_nodes, *patterns, recursive=recursive, contained=contained)

    @staticmethod
    def match_pattern(
        src_nodes: Sequence[NodeProtocol],
        patterns: Sequence[NodeProtocol],
        recursive: bool = True,
        *,
        contained: bool = False,
    ) -> Sequence[PatternMatch]:
        """Match source nodes against a list of pattern nodes, optionally recursing into children."""
        return match_pattern(src_nodes, patterns, recursive, contained=contained)


# We should find the highest possible match.
# For example in C++:
#   "int $x; $x;"                                   matches "int x; x;"
#   "int $x = 1; int y = $x;"                       matches "int x = 1; int y = x;"
#   "typedef enum { $x } E; void f() { g($x); }"   matches "typedef enum { x } E; void f() { g(x); }"
# The highest shared type should be chosen as the type of $x.
