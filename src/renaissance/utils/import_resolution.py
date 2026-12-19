# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Read the import statements of a module, and resolve project-internal `from X import Y` to the .py file they import from."""

from typing import cast
lazy from collections.abc import Sequence
lazy from pathlib import Path

import libcst as cst
from libcst import matchers
from libcst.helpers import get_full_name_for_node
lazy import networkx as nx

# libcst's lazy import nodes (PEP 810) are not subclasses of its eager ones.
AnyImport = cst.Import | cst.LazyImport
AnyImportFrom = cst.ImportFrom | cst.LazyImportFrom


def import_from_module(statement: AnyImportFrom) -> str | None:
    """Return the dotted module an import-from names after its leading dots, or None for a bare `from . import x`."""
    return get_full_name_for_node(statement.module) if statement.module is not None else None


def imported_name(alias: cst.ImportAlias) -> str:
    """Return the name an import alias binds: its `as` name if it has one, else the imported name."""
    return alias.evaluated_alias or alias.evaluated_name


def _import_statements(node: cst.CSTNode) -> Sequence[AnyImport | AnyImportFrom]:
    """Return every import statement inside node, lazy and nested ones included."""
    any_import = matchers.OneOf(matchers.Import(), matchers.ImportFrom(), matchers.LazyImport(), matchers.LazyImportFrom())
    return cast("Sequence[AnyImport | AnyImportFrom]", matchers.findall(node, any_import))


def resolve_project_module(importing_file: Path, project_root: Path, module: str | None, level: int) -> Path | None:
    """Resolve one import-from's `(module, level)` to a concrete .py file under `project_root`.

    `level == 0` is an absolute import (`module` is dotted from `project_root`, e.g.
    "redis.typing"). `level >= 1` is relative (PEP 328): anchor at `importing_file`'s own
    directory for level 1, walking up `level - 1` further parent directories for each extra dot
    (`from ..module import x`); `module` is None for a bare `from . import x`, which resolves to
    the anchor directory's own `__init__.py`.

    Tries `<path>/__init__.py` first, then `<path>.py`, as Python does. Returns None if neither exists or if
    resolution would walk above `project_root`, as for a stdlib or third-party import. The returned
    path is always absolute.
    """
    # A relative path can't walk above itself: Path("a.py").parent.parent is still Path(".").
    importing_file = importing_file.absolute()
    project_root = project_root.absolute()
    if level == 0:
        anchor = project_root
    else:
        anchor = importing_file.parent
        for _ in range(level - 1):
            anchor = anchor.parent
        if project_root not in (anchor, *anchor.parents):
            return None

    if module is None:
        candidates = [anchor / "__init__.py"]
    else:
        module_path = module.replace(".", "/")
        candidates = [anchor / module_path / "__init__.py", anchor / f"{module_path}.py"]
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def _parsed_module(file: Path) -> cst.Module | None:
    """Return the parsed module of `file`, in the encoding it declares (UTF-8 by default), or None if it can't be read or parsed."""
    try:
        return cst.parse_module(file.read_bytes())
    # TODO(FrancescoPezzella): libcst raises CSTLogicError on an implicit concatenation of t-strings, like `t"a" t"b"`,
    #  which is valid code.
    #  https://github.com/Instagram/LibCST/issues/1485
    # It raises SyntaxError on null bytes and on an unknown encoding.
    except OSError, UnicodeDecodeError, SyntaxError, cst.ParserSyntaxError, cst.CSTLogicError:
        return None


def _names_bound_by_imports(module: cst.Module) -> set[str]:
    """Return the names the import statements of module bind, nested ones included; `import *` adds none."""
    names: set[str] = set()
    for statement in _import_statements(module):
        if not isinstance(statement.names, cst.ImportStar):
            # `import a.b` binds `a`.
            names.update(imported_name(alias).split(".")[0] for alias in statement.names)
    return names


def imported_project_names(file: Path, project_root: Path) -> dict[Path, frozenset[str]]:
    """Map each project file to the names `file` imports or reads from it.

    Two kinds of dependency are recorded against the resolved origin file:

    - `from module import name`: `alias.name` (the name as declared in the origin module, not
      `alias.asname`) - an aliased import still depends on the original name existing.
    - An attribute read through an imported project module (`import pkg.mod` then `pkg.mod.T`,
      `import pkg.mod as m` then `m.T`, `from pkg import mod` then `mod.T`): the attribute name. When
      the file binds `m` to several modules, as in two functions, it is recorded against each of them.

    Imports that don't resolve inside `project_root` (stdlib/third-party) are skipped. A file that
    can't be read or parsed imports nothing.
    """
    module = _parsed_module(file)
    if module is None:
        return {}
    imported: dict[Path, set[str]] = {}
    module_bindings: dict[str, set[Path]] = {}
    for statement in _import_statements(module):
        if isinstance(statement, AnyImportFrom):
            _record_from_import(file, project_root, statement, imported, module_bindings)
        else:
            _bind_imported_modules(file, project_root, statement, module_bindings)
    _record_module_attribute_reads(module, module_bindings, imported)
    return {path: frozenset(names) for path, names in imported.items()}


class ProjectImportGraph:
    """Which project files import which names from which others."""

    def __init__(self, files: Sequence[Path], project_root: Path) -> None:
        """Read the imports of every file in `files` into a graph with an edge from each importer to each origin."""
        self._project_root = project_root
        self._imports: dict[Path, dict[Path, frozenset[str]]] = {}
        self._graph: nx.DiGraph[Path] = nx.DiGraph()
        self._graph.add_nodes_from(files)
        for file in files:
            self.refresh(file)

    def refresh(self, file: Path) -> None:
        """Read the imports of `file` into the graph again, replacing the edges from `file` to the files it imported from."""
        if file in self._graph:
            self._graph.remove_edges_from(list(self._graph.out_edges(file)))
        self._imports[file] = imported_project_names(file, self._project_root)
        self._graph.add_edges_from((file, origin) for origin in self._imports[file])

    def imported_names(self, file: Path) -> frozenset[str]:
        """Return the names the files of the graph import or read from `file`."""
        if file not in self._graph:
            return frozenset()
        return frozenset[str]().union(*(self._imports[importer][file] for importer in self._graph.predecessors(file)))

    def re_exports(self, file: Path) -> bool:
        """Return whether another file of the graph imports or reads a name from `file` that `file` itself imports.

        With `import *` of `file`, any name it imports counts. A `file` that can't be parsed counts as re-exporting when
        another file imports from it.
        """
        wanted = self.imported_names(file)
        if not wanted:
            return False
        module = _parsed_module(file)
        if module is None:
            return True
        bound = _names_bound_by_imports(module)
        return bool(bound) if "*" in wanted else not bound.isdisjoint(wanted)


def _record_from_import(
    file: Path,
    project_root: Path,
    statement: AnyImportFrom,
    imported: dict[Path, set[str]],
    module_bindings: dict[str, set[Path]],
) -> None:
    """Record `statement`'s imported names against their origin, and bind any alias that is itself a project module."""
    module = import_from_module(statement)
    level = len(statement.relative)
    aliases = [] if isinstance(statement.names, cst.ImportStar) else list(statement.names)
    origin = resolve_project_module(file, project_root, module, level)
    if origin is not None:
        imported.setdefault(origin, set()).update([alias.evaluated_name for alias in aliases] or ["*"])
    for alias in aliases:
        submodule = f"{module}.{alias.evaluated_name}" if module is not None else alias.evaluated_name
        submodule_origin = resolve_project_module(file, project_root, submodule, level)
        if submodule_origin is not None:
            module_bindings.setdefault(imported_name(alias), set()).add(submodule_origin)


def _bind_imported_modules(file: Path, project_root: Path, statement: AnyImport, module_bindings: dict[str, set[Path]]) -> None:
    """Bind each dotted name `statement` makes available to the project module file it refers to, next to earlier ones."""
    for alias in statement.names:
        if alias.evaluated_alias is not None:
            origin = resolve_project_module(file, project_root, alias.evaluated_name, 0)
            if origin is not None:
                module_bindings.setdefault(alias.evaluated_alias, set()).add(origin)
            continue
        # `import a.b.c` binds `a`, and makes `a.b` and `a.b.c` reachable through it.
        parts = alias.evaluated_name.split(".")
        for end in range(1, len(parts) + 1):
            prefix = ".".join(parts[:end])
            origin = resolve_project_module(file, project_root, prefix, 0)
            if origin is not None:
                module_bindings.setdefault(prefix, set()).add(origin)


def _record_module_attribute_reads(module: cst.Module, module_bindings: dict[str, set[Path]], imported: dict[Path, set[str]]) -> None:
    """Record every `<bound name>.<attr>` in `module` as a dependency on `attr` in each module file bound to the name."""
    if not module_bindings:
        return
    for node in matchers.findall(module, matchers.Attribute()):
        attribute = cast("cst.Attribute", node)
        dotted = _dotted_name(attribute.value)
        if dotted is None:
            continue
        for origin in module_bindings.get(dotted, ()):
            imported.setdefault(origin, set()).add(attribute.attr.value)


def _dotted_name(expression: cst.BaseExpression) -> str | None:
    """Return `expression` as a dotted name (`a.b.c`) if it is a plain name/attribute chain, else None."""
    if isinstance(expression, cst.Name):
        return expression.value
    if isinstance(expression, cst.Attribute):
        base = _dotted_name(expression.value)
        return f"{base}.{expression.attr.value}" if base is not None else None
    return None
