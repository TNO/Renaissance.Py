# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that replaces imports of TypeVar, ParamSpec and TypeVarTuple names from the project by local declarations."""

from pathlib import Path
lazy from collections.abc import Sequence

import libcst as cst

from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_parameter_localization import Localization, plan_localizations
from renaissance.recipes.type_parameter_rules import outcomes_of
from renaissance.utils.cst_utils import names_read_by
from renaissance.utils.import_resolution import is_import_line


class LocalizeTypeParameters(PythonRefactoring[PythonCstNode]):
    """Replace imports of TypeVar, ParamSpec and TypeVarTuple names from the target project by local declarations.

    Imports are resolved against project_root. Where safe, the import is dropped and a copy of the origin's declaration,
    plus the imports it needs, is added after the file's last import.

    Attributes:
        project_root: Root that absolute imports resolve from; the file's own directory if None.
        ignore_localize_origins: Absolute paths of files whose declarations are never copied into their importers.
        localize_imports: When False, no declaration is copied into the files importing it.

    """

    project_root: Path | None = None
    ignore_localize_origins: frozenset[Path] = frozenset()
    localize_imports: bool = True

    def __init__(self, file: Path, tree: PythonCstNode | None = None) -> None:
        """Prepare the recipe for file, parsed with the CST backend unless tree is that parse already."""
        super().__init__(file, PythonCstNode, tree)

    def run(self) -> None:
        """Localize every imported name where that is safe, then commit the result if anything changed.

        Each imported name becomes an Outcome with its kind: changed if localized, else with its UnsafeReason. A name
        from an ignore_localize_origins file, or any name when localize_imports is False, keeps its import and is an
        Outcome that is not changed and has no reason.

        Raises:
            SyntaxError: if an origin file can't be parsed.

        """
        project_root = self.project_root if self.project_root is not None else Path(self.filename).parent
        plan = plan_localizations(
            self.typed_root.translation_unit.atu,
            Path(self.filename),
            project_root,
            localize_imports=self.localize_imports,
            ignore_origins=self.ignore_localize_origins,
        )
        self._place_localizations(plan.localizations)
        ignored = [Outcome(name, changed=False, kind=plan.kinds.get(name)) for name in sorted(plan.ignored_names)]
        self.outcomes = [*outcomes_of(plan.results, plan.unsafe_reasons, plan.kinds), *ignored]
        if any(outcome.changed for outcome in self.outcomes):
            self.commit()

    def _place_localizations(self, localizations: list[Localization]) -> None:
        """Write the localizations: narrow or drop each import, then add the needed imports and declarations after the last one.

        Each needed import is added once, before the declarations; if every import is dropped, they take the place of the
        last one. A localization is written in place of its import instead when that import shares a line with other
        statements and would be dropped, when no import remains to go after, or when a statement in between reads one
        of its names.
        """
        body = self.typed_root.translation_unit.atu.body
        wrappers = self.typed_root.translation_unit.wrappers
        dropped = {id(item.line) for item in localizations if not item.kept}
        anchor, replaces_anchor = self._anchor_index(body, dropped)
        if anchor is None:
            for item in localizations:
                self._write_in_place(item)
            return

        imports: list[str] = []
        declarations: list[str] = []
        anchor_raw: cst.ImportFrom | None = None
        for item in localizations:
            if not self._goes_after_last_import(item, body, anchor):
                self._write_in_place(item)
                continue
            imports.extend(item.imports)
            declarations.extend(item.declarations)
            if replaces_anchor and item.line is body[anchor]:
                anchor_raw = item.raw
            elif item.kept:
                self._narrow(item)
            else:
                self._drop(item)

        if not declarations:
            return
        text = "\n".join([*dict.fromkeys(imports), *declarations])
        if anchor_raw is not None:
            self.replace(text, wrappers[anchor_raw], include_whitespace=False, include_comments=False)
        else:
            self.insert_after(f"\n{text}", wrappers[body[anchor]], include_whitespace=False, include_comments=True)

    def _anchor_index(self, body: Sequence[cst.BaseStatement], dropped: set[int]) -> tuple[int | None, bool]:
        """Return the index in body of the statement that localized text goes after, and whether it replaces that statement.

        The anchor is the last import line that stays. If every import is dropped, it is the last dropped line holding
        a single statement, whose place the text takes. The index is None when body has neither.
        """
        anchor = max(
            (index for index, statement in enumerate(body) if is_import_line(statement) and id(statement) not in dropped),
            default=None,
        )
        if anchor is not None:
            return anchor, False
        anchor = max(
            (
                index
                for index, statement in enumerate(body)
                if id(statement) in dropped and isinstance(statement, cst.SimpleStatementLine) and len(statement.body) == 1
            ),
            default=None,
        )
        return anchor, True

    def _write_in_place(self, item: Localization) -> None:
        """Replace the names of item where its import is: its needed imports and declarations follow the kept names, if any."""
        wrappers = self.typed_root.translation_unit.wrappers
        text = "\n".join([*item.imports, *item.declarations])
        if not item.kept:
            self.replace(text, wrappers[item.raw], include_whitespace=False, include_comments=False)
            return
        self._narrow(item)
        self.insert_after(f"\n{text}", wrappers[item.line], include_whitespace=False, include_comments=True)

    def _drop(self, item: Localization) -> None:
        """Remove the import of item, with the comment trailing it, from its line."""
        wrappers = self.typed_root.translation_unit.wrappers
        targets = [wrappers[item.raw]]
        comment = item.line.trailing_whitespace.comment
        if comment is not None:
            targets.append(wrappers[comment])
        self.remove(targets, include_comments=False)

    def _narrow(self, item: Localization) -> None:
        """Replace the import of item with one that only imports its kept names, keeping its comments."""
        module = self.typed_root.translation_unit.atu
        narrowed = module.code_for_node(item.raw.with_changes(names=item.kept, semicolon=cst.MaybeSentinel.DEFAULT))
        self.replace(narrowed, self.typed_root.translation_unit.wrappers[item.raw], include_whitespace=False, include_comments=False)

    def _goes_after_last_import(self, item: Localization, body: Sequence[cst.BaseStatement], anchor: int) -> bool:
        """Return True if item can be written after body[anchor], the last import that stays.

        It can't if its import would be dropped from a line with other statements, or if a non-import statement between
        that import and the anchor reads one of its names.
        """
        if not item.kept and len(item.line.body) != 1:
            return False
        index = next(position for position, statement in enumerate(body) if statement is item.line)
        return not any(not is_import_line(statement) and item.names & names_read_by(statement) for statement in body[index + 1 : anchor])
