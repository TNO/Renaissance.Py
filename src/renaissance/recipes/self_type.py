# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that replaces a TypeVar that annotates `self` or `cls` by PEP 673 `Self`."""

import ast
import re
from typing import NamedTuple
lazy from collections.abc import Iterator

from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_checking_to_lazy import TYPE_CHECKING_BLOCKS
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode

_PARAMETERS = "$$params=$$defaults, *$$varargs, $$keyword_only=$$keyword_defaults, **$$kwargs"
METHODS = (
    f"def $f($s: $t, {_PARAMETERS}) -> $t:\n    $$body",
    f"@classmethod\ndef $f($s: type[$t], {_PARAMETERS}) -> $t:\n    $$body",
    f"def __new__($s: type[$t], {_PARAMETERS}) -> $t:\n    $$body",
)
TYPE_VARIABLES = ("$t = TypeVar($$args)", "$t = TypeVar($$args, $$names=$$values)")
FROM_IMPORT = "from $module import $$names"
FUTURE_ANNOTATIONS = "from __future__ import annotations"
SELF_MODULES = frozenset({"typing", "typing_extensions"})
TYPE_PARAMETERS = (ast.TypeVar, ast.ParamSpec, ast.TypeVarTuple)
SELF_IMPORT = "from typing import Self\n"


class _SelfName(NamedTuple):
    """How a converted method writes Self, and the statement to put the import of Self before, if it is missing."""

    text: str
    import_target: PythonRstNode | None


class SelfType(PythonRefactoring):
    """Replace a TypeVar that annotates `self` or `cls` of a method, and is its return type, by `Self`.

    `self` or `cls` loses its annotation, and every other use of the TypeVar in the signature becomes `Self`. The
    TypeVar must be declared in this module without constraints, with no bound or with the class or one of its bases
    as bound, and must not be used in the body. A static method, a method of a metaclass or of a class that is generic
    over the TypeVar stays unchanged. `Self` is written `"Self"` when it is only imported under `TYPE_CHECKING` and
    annotations are evaluated; when it is not imported, `from typing import Self` is added before the import of
    `TypeVar`.
    """

    def run(self) -> None:
        """Rewrite every eligible method, then commit the result."""
        create = self.pattern_factory.create_statements
        self_name = self._self_name()
        if self_name is None:
            return
        type_variables = {
            match["$t"]: match.nodes[0].node.value
            for text in TYPE_VARIABLES
            for match in match_pattern(self.body, create(text), recursive=False)
        }
        converted = False
        for text in METHODS:
            for match in match_pattern(self.body, create(text)):
                name = _type_variable_name(match.expansions["$t"][0].node)
                declaration = type_variables.get(name) if name else None
                if name and isinstance(declaration, ast.Call) and self._can_be_self(match.nodes[0], name, declaration):
                    self._convert(match, name, self_name.text)
                    converted = True
        if converted and self_name.import_target is not None:
            self.insert_before(SELF_IMPORT, [self_name.import_target], include_whitespace=False, include_comments=False)
        self.commit()

    def _self_name(self) -> _SelfName | None:
        """Return how to write Self in this module, and the statement to import it before if it is missing.

        Return None if a name Self that is not typing's is bound, or if Self is missing and no module-level statement
        imports TypeVar.
        """
        create = self.pattern_factory.create_statements
        imports = match_pattern(self.body, create(FROM_IMPORT), recursive=False)
        blocks = [
            match.expansions["$$includes"]
            for block in TYPE_CHECKING_BLOCKS
            for match in match_pattern(self.body, create(block), recursive=False)
        ]
        guarded = [match for statements in blocks for match in match_pattern(statements, create(FROM_IMPORT), recursive=False)]
        runtime_self = [match.nodes[0].node for match in imports if _imports_self(match.nodes[0].node)]
        guarded_self = [match.nodes[0].node for match in guarded if _imports_self(match.nodes[0].node)]
        typing_self = [*runtime_self, *guarded_self]
        bindings = [node for statement in self.body for node in ast.walk(statement.node) if _binds_self(node)]
        if any(not any(node is known for known in typing_self) for node in bindings):
            return None
        if runtime_self:
            return _SelfName("Self", None)
        if guarded_self:
            evaluated = not match_pattern(self.body, create(FUTURE_ANNOTATIONS), recursive=False)
            return _SelfName('"Self"' if evaluated else "Self", None)
        type_variable_imports = [match.nodes[0] for match in imports if _imports_type_variable(match.nodes[0].node)]
        return _SelfName("Self", type_variable_imports[0]) if type_variable_imports else None

    def _can_be_self(self, method: PythonRstNode, name: str, declaration: ast.Call) -> bool:
        """Return whether name, declared by declaration, can become Self in method.

        The method must be directly in a class that is not a metaclass and not generic over name, the TypeVar must have no
        constraints and a bound that is the class or one of its bases, and name must only be used in the signature, never
        inside a string with more than name.
        """
        function = method.node
        owner = method.parent.parent if method.parent else None
        if owner is None or not isinstance(owner.node, ast.ClassDef) or not isinstance(function, ast.FunctionDef):
            return False
        cls = owner.node
        bases = self.class_base_arguments(owner)
        bound = next((keyword.value for keyword in declaration.keywords if keyword.arg == "bound"), None)
        signature = [*ast.walk(function.args), *(ast.walk(function.returns) if function.returns else ())]
        return (
            len(declaration.args) == 1
            and all(keyword.arg == "bound" for keyword in declaration.keywords)
            and (bound is None or _type_variable_name(bound) in {cls.name, *bases})
            and "type" not in bases
            and not any(_refers_to(node, name) for base in [*cls.bases, *cls.keywords] for node in ast.walk(base))
            and not any(isinstance(parameter, TYPE_PARAMETERS) and parameter.name == name for parameter in cls.type_params)
            and not any(_refers_to(node, name) for statement in function.body for node in ast.walk(statement))
            and not any(_refers_to(node, name) and _type_variable_name(node) != name for node in signature)
        )

    def _convert(self, match: PatternMatch, name: str, self_text: str) -> None:
        """Remove the annotation of `self` or `cls` of the method in match, and write self_text for each use of name."""
        parameter = match.expansions["$s"][0].parent
        self.replace(match["$s"], [parameter], include_whitespace=False, include_comments=False)
        for node in _descendants(match.nodes[0], parameter):
            if _type_variable_name(node.node) == name:
                self.replace(self_text, [node], include_whitespace=False, include_comments=False)


def _descendants(node: PythonRstNode, skipped: PythonRstNode) -> Iterator[PythonRstNode]:
    """Yield the descendants of node, without skipped and its descendants."""
    for child in node.children:
        if child is not skipped:
            yield child
            yield from _descendants(child, skipped)


def _type_variable_name(node: ast.AST) -> str | None:
    """Return the name that node refers to as a type: the id of a Name, or a string as in `"T"`."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _refers_to(node: ast.AST, name: str) -> bool:
    """Return whether node is the Name name, or a string that holds name as a word."""
    if isinstance(node, ast.Name):
        return node.id == name
    return isinstance(node, ast.Constant) and isinstance(node.value, str) and re.search(rf"\b{re.escape(name)}\b", node.value) is not None


def _imports_self(statement: ast.AST) -> bool:
    """Return whether statement is `from typing import Self` or the same from typing_extensions, among other names."""
    return (
        isinstance(statement, ast.ImportFrom)
        and statement.module in SELF_MODULES
        and any(alias.name == "Self" and alias.asname is None for alias in statement.names)
    )


def _imports_type_variable(statement: ast.AST) -> bool:
    """Return whether statement imports the name TypeVar."""
    return isinstance(statement, ast.ImportFrom) and any(alias.name == "TypeVar" and alias.asname is None for alias in statement.names)


def _binds_self(node: ast.AST) -> bool:
    """Return whether node binds the name Self: an import, an assignment, a function or a class."""
    match node:
        case ast.Import(names=names) | ast.ImportFrom(names=names):
            return any((alias.asname or alias.name.split(".")[0]) == "Self" for alias in names)
        case ast.Name(id="Self", ctx=ast.Store()):
            return True
        case ast.FunctionDef(name="Self") | ast.AsyncFunctionDef(name="Self") | ast.ClassDef(name="Self"):
            return True
        case _:
            return False
