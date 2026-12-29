# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""The Python files of a project, and what they use from each other."""

import re
from collections import Counter
from pathlib import Path
from typing import NamedTuple
lazy from collections.abc import Sequence

from libcst import CSTLogicError, ParserSyntaxError

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.integrations.python.ast.factory import PythonFactory, PythonPatternFactory
from renaissance.project.project_scanner import PythonScanner
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
from renaissance.utils.ast_utils import traverse


class PythonProject:
    """The Python files under a root directory."""

    def __init__(self, root: Path) -> None:
        """Prepare to search the Python files under root, stubs included."""
        self._scanner = PythonScanner(str(root), suffixes=(".py", ".pyi"))
        self._pattern_factory = PythonPatternFactory(PythonFactory(PythonCstNode))
        # The content of each file that was parsed, and its uses.
        self._uses: dict[Path, tuple[bytes, _Uses | None]] = {}

    def uses_elsewhere(self, file: Path, name: str) -> bool:
        """Return whether a file of the project other than file can use name from file.

        In doubt the answer is True: modules are compared by the last part of their name only, an attribute with that name
        counts on any object, also in a string, and so does the name in the text of a file that cannot be parsed. A name for
        getattr counts for any module, unless a dict maps it to another module of the project. A file that changed since
        the previous question is read again.
        """
        origin = file.resolve()
        files = (Path(source).resolve() for source in self._scanner.find_sources())
        return any(self._can_use(other, origin, name) for other in files if other != origin)

    def _can_use(self, file: Path, origin: Path, name: str) -> bool:
        """Return whether file can use name from the file origin."""
        content = file.read_bytes()
        if not re.search(rf"(?<!\w){re.escape(name)}(?!\w)|\bimport[\s\\]*\*", content.decode(errors="replace")):
            return False
        if file not in self._uses or self._uses[file][0] != content:
            self._uses[file] = (content, self._read_uses(file))
        uses = self._uses[file][1]
        return uses is None or uses.can_include(origin, name)

    def _read_uses(self, file: Path) -> _Uses | None:
        """Return what file can use from other files, or None if it cannot be parsed."""
        try:
            # TODO(FrancescoPezzella): libcst raises CSTLogicError on valid code with two t-strings in a row, like `t"a" t"b"`.
            #  https://github.com/Instagram/LibCST/issues/1485
            root = PythonCstNode.load(file)
        except ParserSyntaxError, CSTLogicError, UnicodeDecodeError:
            return None
        nodes = list(traverse(root))
        from_imports = match_pattern(root.children, self._pattern_factory.create_statements("from $module import $$names"))
        values = [node.properties.get("value") for node in nodes if node.parser_kind == "SimpleString"]
        strings = [value for value in values if isinstance(value, str)]
        exports = self._exports(nodes)
        return _Uses(
            imports=[_from_import(match) for match in from_imports],
            attributes={_attribute_name(node) for node in nodes if node.parser_kind == "Attribute"},
            getattr_names=self._getattr_names(root, strings, exports),
            exports=exports,
            dotted_strings=[string for string in strings if "." in string],
        )

    def _exports(self, nodes: Sequence[PythonCstNode]) -> list[tuple[str, str]]:
        """Return the name and the last part of the module for each dict item in nodes such as `"T": "pkg.types"`.

        The module must have a dot and be in the project, because another string can be a label, as in `"T": "parameter"`.
        """
        items = [item for node in nodes if (item := _string_item(node)) and "." in item[1]]
        if not items:
            return []
        modules = {name for source in self._scanner.find_sources() for name in _module_names(Path(source))}
        return [(name, module.rpartition(".")[2]) for name, module in items if module.lstrip(".") in modules]

    def _getattr_names(self, root: PythonCstNode, strings: Sequence[str], exports: Sequence[tuple[str, str]]) -> set[str]:
        """Return the values of strings, all strings in root, that root can give to getattr; none if it does not call it.

        The name in a declaration, such as `T = TypeVar("T")`, is not one of them, and neither is a name in exports.
        """
        if not match_pattern(root.children, [self._pattern_factory.create_expression("getattr($object, $$name)")]):
            return set()
        declaration = self._pattern_factory.create_statements("$name = $constructor($text, $$args, **$$kws)")
        declared = (match for match in match_pattern(root.children, declaration) if match["$name"] == _string_value(match["$text"]))
        explained = Counter(match["$name"] for match in declared) + Counter(name for name, _ in exports)
        return set(Counter(strings) - explained)


class _Uses(NamedTuple):
    """What a file can use from other files.

    Attributes:
        imports: The last part of the module of each from-import, and the names it imports, with `*` for a star import.
        attributes: The names of the attributes it reads.
        getattr_names: The names it can read with getattr from any module.
        exports: The names that a dict maps to a module, each with the last part of that module.
        dotted_strings: The strings with a dot, which can hold an attribute as in `"types.T"`.

    """

    imports: Sequence[tuple[str, set[str]]]
    attributes: set[str]
    getattr_names: set[str]
    exports: Sequence[tuple[str, str]]
    dotted_strings: Sequence[str]

    def can_include(self, origin: Path, name: str) -> bool:
        """Return whether one of the uses can be name from the file origin."""
        # `from . import T` and `from .. import T` name no module: they import from a package.
        modules = {"", origin.parent.name} if origin.name == "__init__.py" else {origin.stem}
        return (
            any(module in modules and not names.isdisjoint({name, "*"}) for module, names in self.imports)
            or name in self.attributes | self.getattr_names
            or any(exported == name and module in modules for exported, module in self.exports)
            or any(re.search(rf"\.{re.escape(name)}(?!\w)", string) for string in self.dotted_strings)
        )


def _string_item(node: PythonCstNode) -> tuple[str, str] | None:
    """Return the key and the value of node if it is an item of a dict and both are strings, else None."""
    if node.parser_kind != "DictElement":
        return None
    match [child.properties.get("value") for child in node.children if child.parser_kind == "SimpleString"]:
        case [str(key), str(value)]:
            return key, value
        case _:
            return None


def _module_names(file: Path) -> set[str]:
    """Return the names that can mean the module in file, such as `types`, `pkg.types` and `src.pkg.types`."""
    parts = file.parent.parts if file.stem == "__init__" else file.with_suffix("").parts
    return {".".join(parts[start:]) for start in range(len(parts))}


def _from_import(match: PatternMatch) -> tuple[str, set[str]]:
    """Return the last part of the module in match, a from-import, and the names it imports, with `*` for a star import."""
    # Spaces and a line break can follow a dot, as in `pkg . types`.
    module = re.split(r"[.\s\\]+", match["$module"])[-1]
    # Each name is on a line of its own, and can have `as` after it.
    return module, set(re.findall(r"^[^\s\\]+", match["$$names"], re.MULTILINE))


def _attribute_name(attribute: PythonCstNode) -> str:
    """Return the name that attribute reads, such as `T` for `(types.T)`."""
    return [child.name for child in attribute.children if child.parser_kind == "Name"][-1]


def _string_value(string: str) -> str:
    """Return the text between the quotes of string, or string itself if it has a prefix, as in `b"T"`."""
    return string.strip("'\"")
