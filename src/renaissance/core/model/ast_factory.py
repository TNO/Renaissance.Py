# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Factory for creating instances of ASTNode."""

from collections.abc import Sequence
from pathlib import Path

lazy from renaissance.core.model.ast_node import ASTNode


class ASTFactory:
    """A factory class for creating instances of ASTNode.

    Attributes:
        clazz (type[ASTNode]): The class type of the AST nodes to be created.
        extra_args (Optional[Sequence[str]]): Additional arguments to be passed during the creation of AST nodes.
        working_dir (Path): The working directory of the parser; the current directory by default.

    """

    def __init__(
        self,
        clazz: type[ASTNode],
        extra_args: Sequence[str] | None = None,
        working_dir: Path | None = None,
    ) -> None:
        """AI: Configure a factory that creates AST nodes of the given node-implementation type."""
        # TODO(FrancescoPezzella): Make ASTFactory generic over the node class (clazz: type[NodeT], returning NodeT) so callers get the
        #  concrete node type instead of ASTNode[Unknown, Unknown]. The bound must also accept PythonRstNode, which is not an ASTNode.
        #  https://github.com/TNO/Renaissance.Py/issues/149
        self.clazz = clazz
        self.extra_args: Sequence[str] = extra_args if isinstance(extra_args, Sequence) else []
        # TODO: Why not
        # self.extra_args: Sequence[str] = [] if extra_args is None else extra_args    or
        # self.extra_args: Sequence[str] = extra_args if extra_args else []             ?
        # As the logic is about providing a value when none is provided.
        # In other words, the type of the optional argument is not relevant for the logic.
        self.working_dir = working_dir or Path.cwd()

    def create(self, file_path: Path) -> ASTNode:
        """AI: Parse the source file at file_path into an ASTNode using the configured node type."""
        atu = self.clazz.load(
            file_path=file_path,
            extra_args=self.extra_args,
            working_dir=self.working_dir,
        )
        assert isinstance(atu, self.clazz), "The loaded AST node is not an instance of the expected type"
        return atu

    def create_from_text(self, text: str, file_name: str) -> ASTNode:
        """AI: Parse source text (attributed to file_name) into an ASTNode using the configured node type."""
        atu = self.clazz.load_from_text(text, file_name, extra_args=self.extra_args, working_dir=self.working_dir)
        assert isinstance(atu, self.clazz), "The loaded AST node is not an instance of the expected type"
        return atu
