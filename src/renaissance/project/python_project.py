# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The Python files of a project, and what they use from each other."""

import re
from pathlib import Path
lazy from collections.abc import Sequence

from libcst import CSTLogicError, ParserSyntaxError

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.project.project_scanner import PythonScanner
from renaissance.syntax_tree.match_finder import match_pattern
from renaissance.utils.ast_utils import traverse


class PythonProject:
    """The Python files under a root directory."""

    def __init__(self, root: Path) -> None:
        """Prepare to search the Python files under root, stubs included."""
        self._scanner = PythonScanner(str(root), suffixes=(".py", ".pyi"))
        self._pattern_factory = PythonPatternFactory(PythonFactory(PythonCstNode))

    def uses_elsewhere(self, file: Path, name: str) -> bool:
        """Return whether a file of the project other than file can use name from file.

        In doubt the answer is True: modules are compared by the last part of their name only, an attribute with that name
        counts on any object, also in a string, and so does the name in the text of a file that cannot be parsed. The files are
        read again for each question.
        """
        origin = file.resolve()
        files = (Path(source).resolve() for source in self._scanner.find_sources())
        return any(self._can_use(other, origin, name) for other in files if other != origin)

    def _can_use(self, file: Path, origin: Path, name: str) -> bool:
        """Return whether file can use name from the file origin."""
        text = file.read_bytes().decode(errors="replace")
        if not re.search(rf"(?<!\w){re.escape(name)}(?!\w)|\bimport[\s\\]*\*", text):
            return False
        try:
            root = PythonCstNode.load(file)
        except ParserSyntaxError, CSTLogicError, UnicodeDecodeError:
            return True
        return (
            self._imports(root, origin, name)
            or self._reads_attribute(root, name)
            or self._can_get_attribute(root, name)
            or _names_attribute_in_string(root, name)
        )

    def _imports(self, root: PythonCstNode, origin: Path, name: str) -> bool:
        """Return whether an import in root takes name, or every name, from a module that is named like origin."""
        from_imports = match_pattern(root.children, self._pattern_factory.create_statements("from $module import $$names"))
        return any(
            _is_named_like(match.expansions["$module"][0], origin) and _includes(match.expansions["$$names"], name)
            for match in from_imports
        )

    def _reads_attribute(self, root: PythonCstNode, name: str) -> bool:
        """Return whether root reads an attribute with name, on any object."""
        return bool(match_pattern(root.children, [self._pattern_factory.create_expression(f"$object.{name}")]))

    def _can_get_attribute(self, root: PythonCstNode, name: str) -> bool:
        """Return whether root calls getattr and has name as a string, other than in a declaration such as `T = TypeVar("T")`."""
        if not match_pattern(root.children, [self._pattern_factory.create_expression("getattr($object, $$name)")]):
            return False
        is_name = re.compile(rf"""\w*(['"]+){re.escape(name)}\1""").fullmatch
        strings = [node for node in traverse(root) if node.parser_kind == "SimpleString" and is_name(node.signature)]
        declaration = self._pattern_factory.create_statements(f'{name} = $constructor("{name}", $$args, **$$kws)')
        return len(strings) > len(match_pattern(root.children, declaration))


def _is_named_like(module: PythonCstNode, origin: Path) -> bool:
    """Return whether module, the module of a from-import, can be the file origin."""
    # Spaces and a line break can follow a dot, as in `pkg . types`.
    last_part = re.split(r"[.\s\\]+", module.signature)[-1]
    if origin.name == "__init__.py":
        # `from . import T` and `from .. import T` name no module: they import from a package.
        return last_part in {"", origin.parent.name}
    return last_part == origin.stem


def _includes(imported_names: Sequence[PythonCstNode], name: str) -> bool:
    """Return whether imported_names, the names of a from-import, has name or is a star."""
    return any(imported.name == name or imported.parser_kind == "ImportStar" for imported in imported_names)


def _names_attribute_in_string(root: PythonCstNode, name: str) -> bool:
    """Return whether a string in root has name as an attribute, as in `"types.T"`."""
    return any(node.parser_kind == "SimpleString" and re.search(rf"\.{re.escape(name)}(?!\w)", node.signature) for node in traverse(root))
