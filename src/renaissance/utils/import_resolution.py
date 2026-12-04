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

from renaissance.utils.cst_utils import assigned_names, module_statements

# libcst's lazy import nodes (PEP 810) are not subclasses of its eager ones.
AnyImport = cst.Import | cst.LazyImport
AnyImportFrom = cst.ImportFrom | cst.LazyImportFrom


def import_from_module(statement: AnyImportFrom) -> str | None:
    """Return the dotted module an import-from names after its leading dots, or None for a bare `from . import x`."""
    return get_full_name_for_node(statement.module) if statement.module is not None else None


def imported_name(alias: cst.ImportAlias) -> str:
    """Return the name an import alias binds: its `as` name if it has one, else the imported name."""
    return alias.evaluated_alias or alias.evaluated_name


def import_from_text(statement: AnyImportFrom) -> str:
    """Return what follows `from` in an import-from: its leading dots and dotted module, e.g. "..pkg.mod"."""
    return "." * len(statement.relative) + (import_from_module(statement) or "")


def is_import_line(statement: cst.BaseStatement) -> bool:
    """Return True if statement is a line made only of import statements."""
    return isinstance(statement, cst.SimpleStatementLine) and all(isinstance(small, AnyImport | AnyImportFrom) for small in statement.body)


def from_import_sources(module: cst.Module) -> dict[str, tuple[str, int] | None]:
    """Map every name bound at module level to its `from` import's (module, level), or None if bound otherwise.

    Names bound by a class, function, assignment or plain `import` map to None.
    """
    sources: dict[str, tuple[str, int] | None] = {}
    for statement in module_statements(module):
        if isinstance(statement, AnyImportFrom):
            source = (import_from_module(statement) or "", len(statement.relative))
            if isinstance(statement.names, cst.ImportStar):
                sources["*"] = source
            else:
                for alias in statement.names:
                    sources[imported_name(alias)] = source
        elif isinstance(statement, AnyImport):
            for alias in statement.names:
                sources[imported_name(alias).split(".")[0]] = None
        elif isinstance(statement, cst.ClassDef | cst.FunctionDef):
            sources[statement.name.value] = None
        elif isinstance(statement, cst.Assign | cst.AnnAssign):
            sources.update(dict.fromkeys(assigned_names(statement)))
    return sources


def from_import_binding(module: cst.Module, name: str) -> tuple[AnyImportFrom, cst.ImportAlias] | None:
    """Return the module-level `from` import and the alias that bind name, or None if another statement binds it last."""
    if from_import_sources(module).get(name) is None:
        return None
    binding: tuple[AnyImportFrom, cst.ImportAlias] | None = None
    for statement in module_statements(module):
        if isinstance(statement, AnyImportFrom) and not isinstance(statement.names, cst.ImportStar):
            binding = next(((statement, alias) for alias in statement.names if imported_name(alias) == name), binding)
    return binding


def _import_statements(node: cst.CSTNode) -> Sequence[AnyImport | AnyImportFrom]:
    """Return every import statement inside node, lazy and nested ones included."""
    any_import = matchers.OneOf(matchers.Import(), matchers.ImportFrom(), matchers.LazyImport(), matchers.LazyImportFrom())
    return cast("Sequence[AnyImport | AnyImportFrom]", matchers.findall(node, any_import))


def imports_name_conditionally(module: cst.Module, name: str) -> bool:
    """Return True if an import inside a module-level `if`/`try` block binds `name`."""
    for statement in module.body:
        if not isinstance(statement, cst.If | cst.Try | cst.TryStar):
            continue
        for node in _import_statements(statement):
            names = node.names
            if not isinstance(names, cst.ImportStar) and any(imported_name(alias).split(".")[0] == name for alias in names):
                return True
    return False


def resolve_project_module(importing_file: Path, project_root: Path, module: str | None, level: int) -> Path | None:
    """Resolve one import-from's `(module, level)` to a concrete .py file under `project_root`.

    `level == 0` is an absolute import (`module` is dotted from `project_root`, e.g.
    "redis.typing"). `level >= 1` is relative (PEP 328): anchor at `importing_file`'s own
    directory for level 1, walking up `level - 1` further parent directories for each extra dot
    (`from ..module import x`); `module` is None for a bare `from . import x`, which resolves to
    the anchor directory's own `__init__.py`.

    Tries `<path>.py` first, then `<path>/__init__.py`. Returns None if neither exists or if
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

    candidate = anchor / (module.replace(".", "/") + ".py") if module is not None else anchor / "__init__.py"
    if candidate.is_file():
        return candidate
    if module is not None:
        candidate_package = anchor / module.replace(".", "/") / "__init__.py"
        if candidate_package.is_file():
            return candidate_package
    return None


def rebase_relative_module(via_module: str | None, via_level: int, origin_file: Path, module: str | None, level: int) -> str | None:
    """Rewrite an import target of the origin module so that the importing file names the same module.

    The importing file reaches the origin (`origin_file`) with `from <via> import ...`, where `via` is
    `via_level` dots followed by `via_module`. The origin's own `from <module> import ...` with `level`
    dots is re-anchored on that same path, e.g. via ".sub.file_1" and "._compat" give ".sub._compat".
    An absolute import (`level == 0`) is returned unchanged.

    Returns the text that follows `from`, or None if the importing file can't name the module: an
    absolute `via` to a top-level origin leaves no package for the relative import to start from.
    """
    if level == 0:
        return module
    parts = via_module.split(".") if via_module is not None else []
    if origin_file.name != "__init__.py":
        parts = parts[:-1]
    dots = via_level
    for _ in range(level - 1):
        if parts:
            parts.pop()
        elif dots > 0:
            dots += 1
        else:
            return None
    if dots == 0 and not parts:
        return None
    if module is not None:
        parts.append(module)
    return "." * dots + ".".join(parts)


def imported_project_names(file: Path, project_root: Path) -> dict[Path, frozenset[str]]:
    """Map each project file to the names `file` imports or reads from it.

    Two kinds of dependency are recorded against the resolved origin file:

    - `from module import name`: `alias.name` (the name as declared in the origin module, not
      `alias.asname`) - an aliased import still depends on the original name existing.
    - An attribute read through an imported project module (`import pkg.mod` then `pkg.mod.T`,
      `import pkg.mod as m` then `m.T`, `from pkg import mod` then `mod.T`): the attribute name.

    Imports that don't resolve inside `project_root` (stdlib/third-party) are skipped. A file that
    can't be read, decoded as UTF-8 or parsed imports nothing.
    """
    try:
        module = cst.parse_module(file.read_text())
    # TODO(FrancescoPezzella): libcst raises CSTLogicError on an implicit concatenation of t-strings, like `t"a" t"b"`,
    #  which is valid code.
    #  https://github.com/Instagram/LibCST/issues/1485
    except OSError, UnicodeDecodeError, cst.ParserSyntaxError, cst.CSTLogicError:
        return {}
    imported: dict[Path, set[str]] = {}
    module_bindings: dict[str, Path] = {}
    for statement in _import_statements(module):
        if isinstance(statement, AnyImportFrom):
            _record_from_import(file, project_root, statement, imported, module_bindings)
        else:
            _bind_imported_modules(file, project_root, statement, module_bindings)
    _record_module_attribute_reads(module, module_bindings, imported)
    return {path: frozenset(names) for path, names in imported.items()}


class ProjectImportGraph:
    """Which project files import which names from which others, kept up to date as files are rewritten."""

    def __init__(self, files: Sequence[Path], project_root: Path) -> None:
        """Read the imports of every file in `files` into a graph with an edge from each importer to each origin."""
        self._files = list(files)
        self._project_root = project_root
        self._imports: dict[Path, dict[Path, frozenset[str]]] = {}
        self._graph: nx.DiGraph[Path] = nx.DiGraph()
        self._graph.add_nodes_from(self._files)
        for file in self._files:
            self.refresh(file)

    def refresh(self, file: Path) -> None:
        """Read the imports of `file` again, replacing the edges that leave it."""
        self._imports[file] = imported_project_names(file, self._project_root)
        self._graph.remove_edges_from(list(self._graph.out_edges(file)))
        self._graph.add_edges_from((file, origin) for origin in self._imports[file])

    def imported_names(self, file: Path) -> frozenset[str]:
        """Return the names the files of the graph import or read from `file`."""
        if file not in self._graph:
            return frozenset()
        return frozenset[str]().union(*(self._imports[importer][file] for importer in self._graph.predecessors(file)))

    def processing_order(self) -> list[list[Path]]:
        """Return the files in groups, each group before every file that imports from it.

        The files of an import cycle form one group, in the order of `files`.
        """
        position = {file: index for index, file in enumerate(self._files)}
        condensed = nx.condensation(self._graph)
        origins_first = reversed(list(nx.topological_sort(condensed)))
        groups = (condensed.nodes[node]["members"] for node in origins_first)
        sorted_groups = (sorted((file for file in group if file in position), key=position.__getitem__) for group in groups)
        return [group for group in sorted_groups if group]


def _record_from_import(
    file: Path,
    project_root: Path,
    statement: AnyImportFrom,
    imported: dict[Path, set[str]],
    module_bindings: dict[str, Path],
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
            module_bindings[imported_name(alias)] = submodule_origin


def _bind_imported_modules(file: Path, project_root: Path, statement: AnyImport, module_bindings: dict[str, Path]) -> None:
    """Bind the dotted name(s) `statement` makes available to the project module file each one refers to."""
    for alias in statement.names:
        if alias.evaluated_alias is not None:
            origin = resolve_project_module(file, project_root, alias.evaluated_name, 0)
            if origin is not None:
                module_bindings[alias.evaluated_alias] = origin
            continue
        # `import a.b.c` binds `a`, and makes `a.b` and `a.b.c` reachable through it.
        parts = alias.evaluated_name.split(".")
        for end in range(1, len(parts) + 1):
            prefix = ".".join(parts[:end])
            origin = resolve_project_module(file, project_root, prefix, 0)
            if origin is not None:
                module_bindings[prefix] = origin


def _record_module_attribute_reads(module: cst.Module, module_bindings: dict[str, Path], imported: dict[Path, set[str]]) -> None:
    """Record every `<bound module>.<attr>` in `module` as a dependency on `attr` in that module's file."""
    if not module_bindings:
        return
    for node in matchers.findall(module, matchers.Attribute()):
        attribute = cast("cst.Attribute", node)
        dotted = _dotted_name(attribute.value)
        origin = module_bindings.get(dotted) if dotted is not None else None
        if origin is not None:
            imported.setdefault(origin, set()).add(attribute.attr.value)


def _dotted_name(expression: cst.BaseExpression) -> str | None:
    """Return `expression` as a dotted name (`a.b.c`) if it is a plain name/attribute chain, else None."""
    if isinstance(expression, cst.Name):
        return expression.value
    if isinstance(expression, cst.Attribute):
        base = _dotted_name(expression.value)
        return f"{base}.{expression.attr.value}" if base is not None else None
    return None
