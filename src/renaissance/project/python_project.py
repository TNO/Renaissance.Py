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


class PythonProject:
    """The Python files under a root directory."""

    def __init__(self, root: Path) -> None:
        """Find the Python files under root."""
        self._files = [Path(source).resolve() for source in PythonScanner(str(root)).find_sources()]
        self._pattern_factory = PythonPatternFactory(PythonFactory(PythonCstNode))

    def uses_elsewhere(self, file: Path, name: str) -> bool:
        """Return whether a file of the project other than file can use name from file.

        In doubt the answer is True: modules are compared by the last part of their name only, an attribute with that name
        counts on any object, and so does the name in the text of a file that cannot be parsed.
        """
        origin = file.resolve()
        return any(self._can_use(other, origin, name) for other in self._files if other != origin)

    def _can_use(self, file: Path, origin: Path, name: str) -> bool:
        """Return whether file can use name from the file origin."""
        name_or_star_import = rb"\b" + re.escape(name.encode()) + rb"\b|\bimport[\s\\]*\*"
        if not re.search(name_or_star_import, file.read_bytes()):
            return False
        try:
            root = PythonCstNode.load(file)
        except ParserSyntaxError, CSTLogicError, UnicodeDecodeError:
            return True
        return self._imports(root, origin, name) or self._reads_attribute(root, name)

    def _imports(self, root: PythonCstNode, origin: Path, name: str) -> bool:
        """Return whether an import in root takes name, or every name, from a module that is named like origin."""
        from_imports = match_pattern(root.children, self._pattern_factory.create_statements("from $module import $$names"))
        return any(
            _is_named_like(match.expansions["$module"][0], origin) and _includes(match.expansions["$$names"], name)
            for match in from_imports
        )

    def _reads_attribute(self, root: PythonCstNode, name: str) -> bool:
        """Return whether root has an attribute with name, on any object."""
        return bool(match_pattern(root.children, [self._pattern_factory.create_expression(f"$object.{name}")]))


def _is_named_like(module: PythonCstNode, origin: Path) -> bool:
    """Return whether module, the module of a from-import, can be the file origin."""
    last_part = module.signature.rpartition(".")[2]
    if origin.name == "__init__.py":
        # `from . import T` and `from .. import T` name no module: they import from a package.
        return last_part in {"", origin.parent.name}
    return last_part == origin.stem


def _includes(imported_names: Sequence[PythonCstNode], name: str) -> bool:
    """Return whether imported_names, the names of a from-import, has name or is a star."""
    return any(imported.name == name or imported.parser_kind == "ImportStar" for imported in imported_names)
