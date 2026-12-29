# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Base processor for Python-specific source refactoring recipes."""

import ast
import importlib
from pathlib import Path
from typing import cast
lazy from collections.abc import Sequence
lazy from enum import StrEnum

from termcolor import colored

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.integrations.python.ast.rst_node import PythonRstNode
from renaissance.integrations.python.ast.util import to_str
from renaissance.recipes.outcome import Outcome
from renaissance.syntax_tree import ASTProcessor
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
from renaissance.syntax_tree.semantic_kind import SemanticKind
from renaissance.utils.text_utils import snake_case


class PythonRefactoring[NodeT: PythonRstNode | PythonCstNode = PythonRstNode](ASTProcessor):
    """Base processor for Python-specific source refactoring recipes.

    NodeT is the node class the file is parsed into: PythonRstNode by default, or PythonCstNode. A subclass picks the
    CST backend with PythonRefactoring[PythonCstNode] and passes the same class as node_class; NodeT then types body.
    See PEP 695 (https://peps.python.org/pep-0695/) for the bound and PEP 696 (https://peps.python.org/pep-0696/)
    for the default.

    Attributes:
        outcomes: What the last run() decided about each subject it looked at; empty before run().

    """

    def __init__(self, file: Path, node_class: type[NodeT] = PythonRstNode) -> None:
        """Prepare a refactoring processor for file, parsed with node_class (the RST backend by default)."""
        factory = PythonFactory(node_class)
        atu = factory.create(file)
        super().__init__(atu, factory, False)
        self.pattern_factory = PythonPatternFactory(self.factory)
        self.black_list_pattern = ".git"
        self.white_list_pattern = ""
        self.outcomes: list[Outcome] = []

    def replace_stmt(self, find: str, repl: str) -> None:
        """Replace all statements matching the find pattern with the repl template, expanding captures."""
        # TODO(FrancescoPezzella): captures are inserted as plain text, so `$a` is also replaced inside `$ab`, the statements
        #  of `$$b` in `if x: $$b` are joined with commas, and `f('p ,)')` loses the comma in its string.
        #  https://github.com/TNO/Renaissance.Py/issues/504
        pattern = self.pattern_factory.create_statements(find)
        for match in match_pattern(self.root.children, pattern):
            replacement = repl
            for exp in match.expansions:
                arg_str = ", ".join([to_str(node) for node in match.expansions[exp]])
                replacement = replacement.replace(exp, arg_str)

            replacement = replacement.replace(" ,)", ")").replace(", )", ")")
            self.replace(replacement, match.nodes, False, False)

    @staticmethod
    def process(class_name, file) -> None:
        """Return a subclass by name using importlib, like Java's Class.forName()."""
        snake = snake_case(class_name)
        module = importlib.import_module(f"renaissance.recipes.{snake}")
        cls = getattr(module, class_name)
        refactor = cls(file)
        if refactor.black_list_pattern in refactor.filename or refactor.white_list_pattern not in refactor.filename:
            print(f"skipping:         {Path(refactor.filename).resolve()}")
            return

        print(colored(f"refactor          {Path(refactor.filename).resolve()}", "green", attrs=["bold"]))
        refactor.run()

    def extract_call_arguments(self, node: PythonRstNode) -> tuple[list[str], dict[str, str]]:
        """Extract positional and keyword arguments from a Call node.

        The input may be a `Call` node itself or any descendant node.
        When given a descendant, this method walks up parent links and uses the first
        ancestor whose semantic kind is `CALL`.

        Returned keyword arguments preserve Python call semantics where keyword
        arguments appear after positional arguments.
        """
        current = node
        while current is not None and current.semantic_kind != SemanticKind.CALL:
            current = current.parent

        call_node = current
        if call_node is None:
            return [], {}

        args_implicit = next((c for c in call_node.children if c.name == "args"), None)
        keywords_implicit = next((c for c in call_node.children if c.name == "keywords"), None)

        positional_args = [arg_node.signature for arg_node in (args_implicit.children if args_implicit else [])]
        keyword_args: dict[str, str] = {}
        for kw_node in keywords_implicit.children if keywords_implicit else []:
            keyword = kw_node.node
            if isinstance(keyword, ast.keyword) and keyword.arg:
                value_node = kw_node.children[0] if kw_node.children else kw_node
                keyword_args[keyword.arg] = value_node.signature

        return positional_args, keyword_args

    def class_declares_base(self, class_node: PythonRstNode, base_name: str) -> bool:
        """Return whether class_node explicitly declares base_name as a base class.

        This check uses only the names declared in the class header's base list,
        so implicit Python inheritance from `object` is not treated as a declared base.
        """
        return base_name in self.class_base_arguments(class_node)

    def class_base_arguments(self, class_node: PythonRstNode) -> list[str]:
        """Return base class signatures explicitly listed in the class declaration.

        Only names inside the parentheses of ``class Name(...):`` are returned.
        The implicit default base object is not returned when no bases are declared.
        """
        bases_implicit = next((c for c in class_node.children if c.name == "bases"), None)
        if bases_implicit is None:
            return []
        return [child.signature for child in bases_implicit.children]

    @property
    def body(self) -> Sequence[NodeT]:
        """Return the module's top-level statements."""
        root = cast("NodeT", cast("object", self.root))
        if isinstance(root, PythonCstNode):
            return cast("Sequence[NodeT]", [child for child in root.children if child.is_statement])
        return cast("Sequence[NodeT]", root.body)

    @property
    def has_byte_order_mark(self) -> bool:
        """Return whether the file starts with a UTF-8 byte order mark.

        An edit then changes the wrong text, because the offsets of the nodes count the mark. Only the CST backend can
        parse such a file.
        """
        root = cast("NodeT", cast("object", self.root))
        return isinstance(root, PythonCstNode) and root.translation_unit.content.startswith("\ufeff")

    def record(self, subject: str, reason: StrEnum | None, kind: str | None = None) -> None:
        """Add the Outcome of subject, of the given kind: unchanged for reason, or changed if reason is None."""
        self.outcomes.append(Outcome(subject, changed=reason is None, reason=reason, kind=kind))

    def run(self) -> None:
        """AI: Run this refactoring recipe. Subclasses override this to perform the refactoring."""


def captured(match: PatternMatch, *placeholders: str) -> list[PythonCstNode]:
    """Return the nodes that placeholders capture in match; a placeholder that its pattern does not have captures nothing."""
    return [node for placeholder in placeholders for node in match.expansions.get(placeholder, [])]


def comment_after(statement: PythonCstNode) -> list[PythonCstNode]:
    """Return the comment on the line where a simple statement ends, in a list that is empty if there is none."""
    line_ends = (child for child in statement.children if child.parser_kind == "TrailingWhitespace")
    return [node for line_end in line_ends for node in line_end.children if node.parser_kind == "Comment"]
