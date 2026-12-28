# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Rewriter that translates AST-level replace/remove/insert actions into byte-level edits."""

import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Protocol, Self, runtime_checkable

from renaissance.common import Rewriter
from renaissance.syntax_tree.match_finder import PatternMatch
from renaissance.utils.ast_utils import is_ancestor_of
from renaissance.utils.text_utils import TextUtils


@runtime_checkable
class Rewritable(Protocol):
    """AI: Structural protocol describing the offset/text shape required for byte-level rewriting."""

    # Read-only members keep the protocol covariant, so implementations may expose them as properties.
    @property
    def offset(self) -> int:
        """Character offset at which this node starts."""
        ...

    @property
    def end_offset(self) -> int:
        """Character offset just past this node's own text."""
        ...

    @property
    def extended_end_offset(self) -> int:
        """Character offset just past this node including trailing trivia."""
        ...

    @property
    def filename(self) -> str:
        """Name of the source file this node was parsed from."""
        ...

    @property
    def parent(self) -> Self | None:
        """Enclosing node, or None at the root."""
        ...

    @property
    def children(self) -> Sequence[Self]:
        """Nodes directly inside this node."""
        ...

    @property
    def text(self) -> str:
        """Source text of this node."""
        ...


class _RewriteActionType(Enum):
    REPLACE = 1
    INSERT_BEFORE = 2
    INSERT_AFTER = 3
    REMOVE = 4  # TODO: Why needed? Why isn't a REMOVE Action Type just a REPLACE Action Type (with an empty string)?


class ASTRewriter:
    """AI: Rewriter that translates AST-level replace/remove/insert actions into byte-level edits."""

    def __init__(
        self,
        node,
        # TODO: see docs/developer/architecture/position-consistency.md - the encoding must come from the adapter, not the host.
        encoding: str = sys.getfilesystemencoding(),
        correct_indent: bool = True,
    ) -> None:
        """AI: Accumulate and apply text rewrites (replace/insert/remove) to an AST node's source."""
        self.__rewrites = _RewriteActions(node, encoding, correct_indent=correct_indent)
        self.__filename = node.filename

    def get_filename(self) -> str:
        """AI: Return the filename of the AST node this rewriter operates on."""
        return self.__filename

    def replace(
        self,
        new_content: str,
        target: Rewritable | Sequence[Rewritable] | PatternMatch | Sequence[PatternMatch],
        include_whitespace: bool = True,
        include_comments: bool = True,
        transforms: Mapping[str, Callable[[str], str]] | None = None,
    ) -> None:
        """Queue a rewrite replacing target's source text with new_content.

        Args:
            new_content: The replacement text; for a `PatternMatch` target, its placeholders are expanded.
            target: The nodes or match to replace.
            include_whitespace: Whether the whitespace around target is replaced as well.
            include_comments: Whether the comments around target are replaced as well.
            transforms: Per placeholder, a function applied to the text of each node bound to it before expansion.

        """
        self.__rewrites.add_rewrite(
            _RewriteAction(_RewriteActionType.REPLACE, target, new_content, include_whitespace, include_comments, transforms or {}),
        )

    def remove(
        self,
        target: Rewritable | Sequence[Rewritable] | PatternMatch | Sequence[PatternMatch],
        include_whitespace: bool = True,
        include_comments: bool = True,
    ) -> None:
        """AI: Queue a rewrite removing target's source text."""
        self.__rewrites.add(_RewriteActionType.REMOVE, target, "", include_whitespace, include_comments)

    def insert_before(
        self,
        new_content: str,
        target: Rewritable | Sequence[Rewritable] | PatternMatch | Sequence[PatternMatch],
        include_whitespace: bool = True,
        include_comments: bool = True,
    ) -> None:
        """AI: Queue a rewrite inserting new_content immediately before target's source text."""
        self.__rewrites.add(
            _RewriteActionType.INSERT_BEFORE,
            target,
            new_content,
            include_whitespace,
            include_comments,
        )

    def insert_after(
        self,
        new_content: str,
        target: Rewritable | Sequence[Rewritable] | PatternMatch | Sequence[PatternMatch],
        include_whitespace: bool = True,
        include_comments: bool = True,
    ) -> None:
        """AI: Queue a rewrite inserting new_content immediately after target's source text."""
        self.__rewrites.add(
            _RewriteActionType.INSERT_AFTER,
            target,
            new_content,
            include_whitespace,
            include_comments,
        )

    def apply_to_string(self) -> str:
        """AI: Return the rewritten source as a string, applying all queued rewrites."""
        return self.__rewrites.apply_to_string()

    def apply(self) -> bytes:
        """AI: Return the rewritten source as bytes, applying all queued rewrites (or the original content if none are queued)."""
        if len(self.__rewrites.rewrites) == 0:
            return self.__rewrites.content
        return self.__rewrites.apply()

    def has_changed(self) -> bool:
        """AI: Return whether any rewrites have been queued."""
        return len(self.__rewrites.rewrites) > 0


@dataclass
class _RewriteAction:
    """Data container for  a rewrite action to be applied later on to the AST."""

    action: _RewriteActionType
    target: Rewritable | Sequence[Rewritable] | PatternMatch | Sequence[PatternMatch]
    replacement: str
    include_whitespace: bool
    include_comments: bool
    transforms: Mapping[str, Callable[[str], str]] = field(default_factory=dict[str, Callable[[str], str]])
    nodes: Sequence[Rewritable] = field(init=False)

    def __post_init__(self) -> None:
        """Derive the nodes the action applies to from its target."""
        self.nodes = self._get_nodes(self.target)

    @staticmethod
    def _get_nodes(
        target: Rewritable | Sequence[Rewritable] | PatternMatch | Sequence[PatternMatch],
    ) -> Sequence[Rewritable]:
        if isinstance(target, Rewritable):
            return [target]
        if isinstance(target, PatternMatch):
            return target.nodes
        assert isinstance(target, Sequence), "type of target violates its type requirements " + type(target).__name__
        if len(target) > 0:
            if isinstance(target[0], Rewritable):
                return [n for n in target if isinstance(n, Rewritable)]
            last = target[-1]
            assert isinstance(last, PatternMatch), "type within Sequence violates its requirements " + type(last).__name__
            return last.nodes
            # TODO: is this correct? Can the other matches indeed be ignored?
        return []


def _is_inside(node: Rewritable, outer: Rewritable) -> bool:
    """Return whether node is a descendant of outer, by its parent links or as a child of outer or a descendant of one.

    The children of a group, such as the dots and name of a module, have another parent than the group.
    """
    return is_ancestor_of(outer, node) or any(child is node or is_ancestor_of(child, node) for child in outer.children)


def _contains(outer: Sequence[Rewritable], inner: Sequence[Rewritable]) -> bool:
    """Return whether outer contains inner: each inner node is in outer or inside one of its nodes, and they are not the same."""
    if len(outer) == len(inner) and all(a is b for a, b in zip(outer, inner, strict=True)):
        return False
    return all(any(container is node or _is_inside(node, container) for container in outer) for node in inner)


def _is_beside(node: Rewritable, start: int, end: int) -> bool:
    """Return whether node has text and all of it is before start or after end."""
    return node.offset < node.end_offset and (node.end_offset <= start or node.offset >= end)


class _RewriteActions:
    """Data container for a list of rewrite actions to be applied later on to the AST."""

    def __init__(
        self,
        node: Rewritable,
        encoding: str,
        correct_indent: bool,
        rewrites: list[_RewriteAction] | None = None,
    ) -> None:
        self.rewrites: list[_RewriteAction] = rewrites or []
        self.node = node
        self.encoding = encoding
        # self.content = self.node.root.binary_file_content()[self.node.offset : self.node.extended_end_offset]
        # TODO: see docs/developer/architecture/position-consistency.md - re-encodes node text instead of using the root buffer.
        self.content = node.text.encode(sys.getfilesystemencoding())
        self.correct_indent = correct_indent

    def add(
        self,
        action: _RewriteActionType,
        target: Rewritable | Sequence[Rewritable] | PatternMatch | Sequence[PatternMatch],
        replacement: str,
        include_whitespace: bool,
        include_comments: bool,
    ) -> None:
        rewrite = _RewriteAction(action, target, replacement, include_whitespace, include_comments)
        self.add_rewrite(rewrite)

    def add_rewrite(self, rewrite: _RewriteAction) -> None:
        self.rewrites.append(rewrite)

    def apply(self) -> bytes:
        """Return the content with the rewrites applied, without those that a replace or remove rewrite overwrites."""
        replacing = self.__replacing_rewrites(self.rewrites)
        rewrites = [rewrite for rewrite in self.rewrites if not any(self.__overwrites(other, rewrite) for other in replacing)]
        self.__check_for_conflicting_rewrites(rewrites)
        rewriter = Rewriter(self.content[:])

        for rewrite in rewrites:
            new_content, nodelist = self.__prepare_replacement_content(rewrite.replacement, rewrite.target, rewrite.transforms)
            if rewrite.action == _RewriteActionType.REPLACE:
                self.__replace(
                    rewriter,
                    new_content,
                    nodelist,
                    rewrite.include_whitespace,
                    rewrite.include_comments,
                )
            elif rewrite.action == _RewriteActionType.INSERT_BEFORE:
                self.__insert(
                    rewriter,
                    new_content,
                    True,
                    nodelist,
                    rewrite.include_whitespace,
                    rewrite.include_comments,
                )
            elif rewrite.action == _RewriteActionType.INSERT_AFTER:
                self.__insert(
                    rewriter,
                    new_content,
                    False,
                    nodelist,
                    rewrite.include_whitespace,
                    rewrite.include_comments,
                )
            elif rewrite.action == _RewriteActionType.REMOVE:
                self.__remove(
                    rewriter,
                    nodelist,
                    rewrite.include_whitespace,
                    rewrite.include_comments,
                )
        return rewriter.apply()

    def apply_to_string(self) -> str:
        return self.apply().decode(self.encoding)

    def __overwrites(self, outer: _RewriteAction, inner: _RewriteAction) -> bool:
        """Return whether the nodes of outer contain those of inner, and none of inner is beside the text that outer replaces.

        A comment above a statement can be a descendant of that statement, but outside its text.
        """
        if not _contains(outer.nodes, inner.nodes):
            return False
        start, end = _RewriteActions.__correct_for_comments_and_whitespace(
            self.node.offset,
            self.content,
            outer.include_whitespace,
            outer.include_comments,
            outer.nodes,
        )
        return not any(_is_beside(node, self.node.offset + start, self.node.offset + end) for node in inner.nodes)

    @staticmethod
    def __replacing_rewrites(rewrites: Sequence[_RewriteAction]) -> list[_RewriteAction]:
        """Return the replace and remove rewrites among rewrites."""
        return [r for r in rewrites if r.action in (_RewriteActionType.REPLACE, _RewriteActionType.REMOVE)]

    def __check_for_conflicting_rewrites(self, rewrites: Sequence[_RewriteAction]) -> None:
        """Raise if two replace/remove rewrites among rewrites target overlapping source ranges.

        Insert rewrites are ignored: they only add text before or after a node without
        overwriting it, so they can be combined with any other rewrite. A node nested inside
        another rewritten node is not treated as overlapping.

        TODO: this only turns silent corruption into a clear error - it doesn't merge
        conflicting rewrites into a correct result. Recipes must still avoid queuing more than
        one rewrite per node/range before a commit.
        """
        # INSERT_BEFORE/AFTER can work with each other and with REPLACE/REMOVE
        all_nodes = [(rewrite, node) for rewrite in self.__replacing_rewrites(rewrites) for node in rewrite.nodes if node != self.node]
        for i, (rewrite_a, node_a) in enumerate(all_nodes):
            for rewrite_b, node_b in all_nodes[i + 1 :]:
                if rewrite_a is rewrite_b or _is_inside(node_a, node_b) or _is_inside(node_b, node_a):
                    continue
                if not (node_a.end_offset < node_b.offset or node_a.offset > node_b.end_offset):
                    raise ValueError(
                        "Conflicting rewrites queued for overlapping source ranges "
                        f"({node_a.offset}-{node_a.end_offset} and {node_b.offset}-{node_b.end_offset}) "
                        "in the same file - applying both would corrupt the output.",
                    )

    def __replace(
        self,
        rewriter: Rewriter,
        new_content: str,
        nodes: Sequence[Rewritable],
        include_whitespace: bool,
        include_comments: bool,
    ) -> None:
        """Replace the content of the given node(s) with new content.

        Args:
            rewriter (Rewriter): The rewriter used to apply the content replacement.
            new_content (str): The new content to insert in the specified range.
            nodes (Sequence[Rewritable]): The nodes whose content is to be replaced.
            include_whitespace (bool): Whether to include surrounding whitespace when determining the replacement range.
            include_comments (bool): Whether to include surrounding comments when determining the replacement range.

        """
        if not nodes:
            return
        start_offset, end_offset = _RewriteActions.__correct_for_comments_and_whitespace(
            self.node.offset,
            self.content,
            include_whitespace,
            include_comments,
            nodes,
        )
        # start_offset =nodes[0].get_start_offset()
        # end_offset =nodes[-1].get_start_offset()+nodes[-1].get_length()+1
        indent = self.derive_indent(start_offset)
        if self.correct_indent:
            if new_content.startswith("\n"):
                # a blank first line would otherwise strand the original indent as trailing whitespace
                start_offset -= indent
            new_content = TextUtils.shift_right(new_content, indent, start_line=1)
        self.__replace_bytes(rewriter, start_offset, end_offset, new_content)

    def __remove(
        self,
        rewriter: Rewriter,
        nodes: Sequence[Rewritable],
        include_whitespace: bool = False,
        include_comments: bool = False,
    ) -> None:
        """Remove a list of AST nodes from the content, optionally including surrounding whitespace and comments.

        Args:
            rewriter (Rewriter): The rewriter used to apply the removal.
            nodes (Sequence[Rewritable]): The list of AST nodes to remove.
            include_whitespace (bool, optional): Whether to include surrounding whitespace in the removal. Defaults to False.
            include_comments (bool, optional): Whether to include surrounding comments in the removal. Defaults to False.

        """
        if not nodes:
            return

        start_offset, end_offset = _RewriteActions.__correct_for_comments_and_whitespace(
            self.node.offset,
            self.content,
            include_whitespace,
            include_comments,
            nodes,
        )
        indent = self.derive_indent(start_offset)
        # remove the indent in front of it
        start_offset -= indent
        # remove the line if it is empty
        if (
            start_offset > 0
            and self.content[start_offset - 1] == ord("\n")
            and (end_offset >= len(self.content) or self.content[end_offset] == ord("\n"))
        ):
            start_offset -= 1
        self.__replace_bytes(rewriter, start_offset, end_offset, "")

    def derive_indent(self, start_offset: int) -> int:
        # TODO(FrancescoPezzella): tabs are not counted, e.g. `if X:\n    $$body` -> `$$body` on `if X:\n\ta\n\tb`
        #  gives `a\n\tb`, which does not parse.
        #  https://github.com/TNO/Renaissance.Py/issues/517
        indent = 0  # len(nodes[0].indent)
        if start_offset > 0:
            while len(self.content) > (start_offset - indent - 1) and self.content[start_offset - indent - 1] == 32:
                indent += 1
        return indent

    def __insert(
        self,
        rewriter: Rewriter,
        new_content: str,
        before: bool,
        nodes: Sequence[Rewritable],
        include_whitespace: bool,
        include_comments: bool,
    ) -> None:
        if not nodes:
            return
        content = self.content
        indent = TextUtils.get_spaces_before(content, nodes[0].offset)
        spaces = " " * indent
        # if flattened_nodes[-1] has a new line after white space then we need to add a new line:
        ext_start_offset, ext_end_offset = _RewriteActions.__correct_for_comments_and_whitespace(
            self.node.offset,
            self.content,
            include_whitespace,
            include_comments,
            nodes,
        )
        white_space = (
            ""
            if not include_whitespace
            else "\n" + spaces
            if ext_end_offset < len(content) and content[ext_end_offset] in b"\n"
            else spaces
        )
        # indent the new content except the first line
        # TODO(FrancescoPezzella): unlike __replace, this ignores correct_indent, so the re-indentation can't be turned off.
        #  https://github.com/TNO/Renaissance.Py/issues/283
        new_content = TextUtils.shift_right(new_content, indent, start_line=1)

        if before:
            # restore the node's original indent, consumed as new_content's first-line indent
            if not white_space and new_content.endswith("\n"):
                new_content += spaces
            self.__replace_bytes(rewriter, ext_start_offset, ext_start_offset, new_content + white_space)
        else:
            self.__replace_bytes(rewriter, ext_end_offset, ext_end_offset, white_space + new_content)

    def __replace_bytes(self, rewriter: Rewriter, start: int, end: int, new_content: str) -> None:
        """Replace the content in the specified range with new content.

        Args:
            rewriter (Rewriter): The rewriter used to apply the byte replacement.
            start (int): The starting index of the range to be replaced.
            end (int): The ending index of the range to be replaced.
            new_content (str): The new content to insert in the specified range.

        """
        rewriter.replace(start, end, new_content.encode(self.encoding))

    def __compose_replacement(
        self,
        replacement: str,
        matches: Sequence[PatternMatch],
        transforms: Mapping[str, Callable[[str], str]],
    ) -> str:
        all_placeholders = {p: n for m in matches for p, n in m.expansions.items()}
        for placeholder, nodes in all_placeholders.items():
            if placeholder not in replacement:
                continue
            quoted_placeholder = re.escape(placeholder)
            transform = transforms.get(placeholder)
            # TODO(FrancescoPezzella): a placeholder in a name is bound to the name as text, e.g. `$a` in `$o.$a`.
            #  https://github.com/TNO/Renaissance.Py/issues/387
            match nodes:
                case [str() as name]:
                    raw_signature = transform(name) if transform else name
                case _:
                    raw_signature = self.__get_texts(nodes, transform)
            while placeholder in replacement:
                pattern = re.compile(r"( *)" + quoted_placeholder)
                matcher = pattern.search(replacement)

                if matcher:
                    spaces = matcher[1]
                    place_holder_length = len(placeholder)
                    index = replacement.index(placeholder)
                    # TODO a regex may be provided between backticks and the groups are used. This needs a better design
                    # The transforms argument of replace() can do the same with a function per placeholder
                    if index + place_holder_length < len(replacement) and replacement[index + place_holder_length] == "`":
                        # ` ` means get regex
                        end_index = replacement.index("`", index + place_holder_length + 1)
                        if not end_index:
                            raise ValueError("No closing ` found")
                        regex = replacement[index + place_holder_length + 1 : end_index]
                        regex_match = re.prefixmatch(regex, raw_signature)
                        if regex_match:
                            raw_signature = "".join(regex_match.groups())
                        place_holder_length = end_index - index + 1
                    # TODO(FrancescoPezzella): this also indents the lines inside a multi-line string in the captured text.
                    #  https://github.com/TNO/Renaissance.Py/issues/283
                    indent_replacement = raw_signature.replace("\n", "\n" + spaces)
                    if (
                        placeholder.startswith("$$")
                        and index + place_holder_length < len(replacement)
                        and replacement[index + place_holder_length] == ";"
                    ):
                        place_holder_length += 1
                    # replace the placeholder with the indent replacement
                    replacement = replacement[:index] + indent_replacement + replacement[index + place_holder_length :]
                else:
                    print("Match doesn't match unexpectedly")
        return replacement

    def __get_texts(self, nodes: Sequence[Rewritable], transform: Callable[[str], str] | None = None) -> str:
        """Return the source from the first of the sibling nodes to the end of the last, dedented to the first.

        The text between the nodes is kept. A node with rewrites queued inside it is replaced by its rewritten text,
        and transform, if given, is applied to the text of each node.
        """
        # TODO(FrancescoPezzella): one multi-line node is not dedented, e.g. `if X:\n    $$body` -> `$$body` on
        #  `if X:\n    if a:\n        b\n    else:\n        c` gives code that does not parse.
        #  https://github.com/TNO/Renaissance.Py/issues/433
        if len(nodes) == 1:
            text = self.__get_text(nodes[0])
            return transform(text) if transform else text
        # TODO(FrancescoPezzella): an empty `$$x` raises IndexError here, e.g. `f($$args)` -> `g($$args)` on `f()`.
        #  https://github.com/TNO/Renaissance.Py/issues/365
        # TODO(FrancescoPezzella): this includes code between the nodes that `$$x` did not capture, e.g. `f($$args, **$$kws)` ->
        #  `g($$args)` on `f(1, k=2, *a)` gives `g(1, k=2, *a)`.
        #  https://github.com/TNO/Renaissance.Py/issues/510
        start = self.cor_offset(nodes[0].offset)
        end = self.cor_offset(nodes[-1].extended_end_offset)
        rewriter = Rewriter(self.content[start:end])
        for node in nodes:
            text = self.__get_text(node)
            if transform:
                text = transform(text)
            if text != node.text:
                rewriter.replace(
                    self.cor_offset(node.offset) - start,
                    self.cor_offset(node.extended_end_offset) - start,
                    text.encode(self.encoding),
                )
        result = rewriter.apply().decode(self.encoding)
        return TextUtils.shift_left(result, self.derive_indent(start), start_line=1)

    def __get_text(self, node: Rewritable) -> str:
        if node == self.node:
            return node.text
        # the descendants may need to be rewritten as well
        rewrites = [
            rewrite
            for rewrite in self.rewrites
            if any(
                _is_inside(rewrite_node, node) and not _is_beside(rewrite_node, node.offset, node.end_offset)
                for rewrite_node in rewrite.nodes
            )
        ]
        if rewrites:
            rewriter = _RewriteActions(node, self.encoding, self.correct_indent, rewrites)
            return rewriter.apply_to_string()
        return node.text

    def __prepare_replacement_content(
        self,
        new_content: str,
        target: PatternMatch | Rewritable | Sequence[Rewritable],
        transforms: Mapping[str, Callable[[str], str]],
    ) -> tuple[str, Sequence[Rewritable]]:
        if isinstance(target, PatternMatch):
            new_content = self.__compose_replacement(new_content, [target], transforms)
            node_list = target.nodes
        else:
            node_list = (
                [target] if isinstance(target, Rewritable) else target
            )  # TODO How to make a Sequence[Rewritable] as type hints also show list[Rewritable]?
        return new_content, node_list

    @staticmethod
    def __correct_for_comments_and_whitespace(
        offset: int,
        content: bytes,
        include_whitespace: bool,
        include_comments: bool,
        nodes: Sequence[Rewritable],
    ) -> tuple[int, int]:
        start_offset = nodes[0].offset - offset
        end_offset = nodes[-1].extended_end_offset - offset
        if include_comments:
            preceding_node = nodes[0].preceding_sibling
            parent = nodes[0].parent
            start_comment_location = 0
            if preceding_node:
                # start after the comment of the preceding node
                start_comment_location = preceding_node.extended_end_offset - offset
                preceding_end_offset = _RewriteActions.__get_comment_after_location(start_comment_location, start_offset, content)
                if preceding_end_offset != (-1, -1):
                    start_comment_location = preceding_end_offset[1]
            elif parent:
                start_comment_location = parent.offset - offset
            # get the comment belonging to the preceding node
            extended_location = _RewriteActions.get_comment_location(start_comment_location, start_offset, content)
            if extended_location != (-1, -1):
                start_offset = extended_location[0]
            next_sibling = nodes[-1].next_sibling
            end_comment_location = next_sibling.offset - offset if next_sibling else parent.end_offset - offset if parent else len(content)
            location_after_comment = _RewriteActions.__get_comment_after_location(end_offset, end_comment_location, content)
            if location_after_comment != (-1, -1):
                end_offset = location_after_comment[1]
        if include_whitespace:
            end_offset = _RewriteActions.__extend_with_whitespace(end_offset, content)
        return start_offset, end_offset

    def cor_offset(self, offset: int):
        return offset - self.node.offset

    @staticmethod
    def get_comment_location(start_offset: int, stop_offset: int, content: bytes) -> tuple[int, int]:
        """Get the location of the comment before the location, but after the stop_location.

        A comment is a line that starts with // or a block that starts with /* and ends with */
        or a line that starts with #.
        """
        # TODO: the // and # branches below only find the single closest comment line
        # search last occurrence of //, /*, # in a byte array
        comment_start = content.rfind(b"//", start_offset, stop_offset)
        if comment_start != -1:
            comment_end = _RewriteActions.__get_end_of_line(content, comment_start)
            return comment_start, comment_end
        comment_start = content.rfind(b"/*", start_offset, stop_offset)
        if comment_start != -1:
            comment_end = content.find(b"*/", comment_start, stop_offset)
            if comment_end != -1:
                comment_end += len("*/")
            return comment_start, comment_end
        comment_start = content.rfind(b"#", start_offset, stop_offset)
        if comment_start != -1:
            comment_end = _RewriteActions.__get_end_of_line(content, comment_start)
            return comment_start, comment_end
        return -1, -1

    @staticmethod
    def __extend_with_whitespace(start_offset: int, content: bytes) -> int:
        end_location = _RewriteActions.__get_end_of_line(content, start_offset)
        text = content[start_offset:end_location]
        for byt in text:
            if byt not in b" \t":
                return start_offset
        return end_location

    @staticmethod
    def __get_comment_after_location(start_offset: int, end_offset: int, content: bytes) -> tuple[int, int]:
        """Get the location of the comment before the location, but after the stop_location.

        A comment is a line that starts with // or a block that starts with /* and ends with */
        or a line that starts with #.
        """
        # TODO: same single-line limitation as get_comment_location - a multi-line trailing
        # comment block is only captured up to its first line here.
        line_end_offset = _RewriteActions.__get_end_of_line(content, start_offset)
        if line_end_offset == -1:
            line_end_offset = len(content)
        comment_start = content.find(b"//", start_offset, line_end_offset)
        if comment_start == -1:
            comment_start = content.rfind(b"#", start_offset, line_end_offset)
        if comment_start != -1:
            return comment_start, line_end_offset
        comment_start = content.rfind(b"/*", start_offset, line_end_offset)
        if comment_start != -1:
            # a block comment must start on the same line but doesn't have to finish on the same line
            comment_end = content.find(b"*/", comment_start, end_offset)
            if comment_end != -1:
                comment_end += len("*/")
            return comment_start, comment_end
        return -1, -1

    @staticmethod
    def __get_end_of_line(content: bytes, start: int) -> int:
        location = content.find(b"\n", start)
        if location == -1:
            return len(content)
        return location
