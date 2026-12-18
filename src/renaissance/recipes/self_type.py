# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that replaces a TypeVar that annotates `self` or `cls` by PEP 673 `Self`."""

import ast
import re
from typing import NamedTuple
lazy from collections.abc import Iterator, Sequence

from renaissance.recipes.outcome import Outcome
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_checking_to_lazy import TYPE_CHECKING_BLOCKS
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode

_PARAMETERS = "$$params=$$defaults, *$$varargs, $$keyword_only=$$keyword_defaults, **$$kwargs"
METHODS = (
    f"def $f[$$type_parameters]($s: $t, {_PARAMETERS}) -> $t:\n    $$body",
    f"@classmethod\ndef $f[$$type_parameters]($s: type[$t], {_PARAMETERS}) -> $t:\n    $$body",
    f"def __new__[$$type_parameters]($s: type[$t], {_PARAMETERS}) -> $t:\n    $$body",
)
TYPE_VARIABLE = "$t = TypeVar($$args, **$$keywords)"
FROM_IMPORT = "from $module import $$names"
FUTURE_ANNOTATIONS = "from __future__ import annotations"
SELF_MODULES = frozenset({"typing", "typing_extensions"})
TYPE_PARAMETERS = (ast.TypeVar, ast.ParamSpec, ast.TypeVarTuple)
SELF_IMPORT = "from typing import Self\n"
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
METACLASSES = frozenset({"type", "ABCMeta", "EnumMeta", "EnumType"})


class _SelfName(NamedTuple):
    """How a converted method writes Self, and the statement to put the import of Self before if it is missing."""

    text: str
    import_target: PythonRstNode | None


class SelfType(PythonRefactoring):
    """Replace a TypeVar that annotates `self` or `cls` of a method, and is its return type, by `Self`.

    `self` or `cls` loses its annotation, and every other use of the TypeVar in an annotation becomes `Self`. The
    TypeVar is a type parameter of the method, removed from its brackets, or is declared in this module. It must have
    no constraints, no default, no bound or the class or one of its bases as bound, and must not be used in the body or
    by another type parameter. A static method, a method of a metaclass or of a class that is generic over the TypeVar
    stays unchanged. `Self` is written `"Self"` when it is only imported under `TYPE_CHECKING` and annotations are
    evaluated; when it is not imported, `from typing import Self` is added before the first import, after a docstring
    and `from __future__` imports.
    """

    def run(self) -> None:
        """Rewrite every eligible method, then commit the result.

        Each converted method becomes a changed Outcome, named `Class.method`.
        """
        self.outcomes = []
        create = self.pattern_factory.create_statements
        self_name = self._self_name()
        if self_name is None:
            return
        type_variables = {
            match["$t"]: match.nodes[0].node.value for match in match_pattern(self.body, create(TYPE_VARIABLE), recursive=False)
        }
        for text in METHODS:
            for match in match_pattern(self.body, create(text)):
                name = _type_variable_name(match.expansions["$t"][0].node)
                if name and self._can_be_self(match.nodes[0], name, type_variables.get(name)):
                    self._convert(match, name, self_name.text)
                    self.outcomes.append(Outcome(_qualified_name(match.nodes[0]), changed=True))
        if self.outcomes and self_name.import_target is not None:
            target = self_name.import_target
            self.insert_before(_self_import(target.node), [target], include_whitespace=False, include_comments=False)
        self.commit()

    def _self_name(self) -> _SelfName | None:
        """Return how to write Self in this module, and the statement to import it before if it is missing.

        Return None if a name Self that is not typing's is bound.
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
        bindings = [node for statement in self.body for node in ast.walk(statement.node) if _binds(node, "Self")]
        if any(not any(node is known for known in typing_self) for node in bindings):
            return None
        if runtime_self:
            return _SelfName("Self", None)
        if guarded_self:
            evaluated = not match_pattern(self.body, create(FUTURE_ANNOTATIONS), recursive=False)
            return _SelfName('"Self"' if evaluated else "Self", None)
        return _SelfName("Self", _import_target(self.body))

    def _can_be_self(self, method: PythonRstNode, name: str, declaration: ast.expr | None) -> bool:
        """Return whether name, a type parameter of method or a TypeVar declared by declaration, can become Self in method.

        The method must be directly in a class that is not a metaclass and not generic over name, and no class or
        function around it may bind name. The TypeVar must be plain and have no bound or the class or one of its bases
        as bound. Name must not be used in the body, and in the annotations only as a type, never inside a string with
        more than name.
        """
        function = method.node
        owner = method.parent.parent if method.parent else None
        if owner is None or not isinstance(owner.node, ast.ClassDef) or not isinstance(function, ast.FunctionDef):
            return False
        cls = owner.node
        bases = self.class_base_arguments(owner)
        bound = _bound(function, name, declaration)
        annotated = [node for annotation in _annotations(method) for node in ast.walk(annotation)]
        values = [node for subscript in annotated for value in _value_arguments(subscript) for node in ast.walk(value)]
        return (
            _is_plain_type_variable(function, name, declaration)
            and (bound is None or _type_variable_name(bound) in {cls.name, *bases})
            and cls.name not in _metaclasses(self.body)
            and not any(_refers_to(node, name) for base in [*cls.bases, *cls.keywords] for node in ast.walk(base))
            and not _is_bound_around(method, name)
            and not any(_refers_to(node, name) for statement in function.body for node in ast.walk(statement))
            and not any(_refers_to(node, name) and _type_variable_name(node) != name for node in annotated)
            and not any(_refers_to(node, name) for node in values)
        )

    def _convert(self, match: PatternMatch, name: str, self_text: str) -> None:
        """Remove the annotation of `self` or `cls` of the method in match, and write self_text for name in the others.

        A type parameter name of the method is removed, with the brackets if it is the only one.
        """
        method = match.nodes[0]
        parameter = match.expansions["$s"][0].parent
        type_parameters = next(child for child in method.children if child.name == "type_params")
        self.replace(match["$s"], [parameter], include_whitespace=False, include_comments=False)
        own = next((child for child in type_parameters.children if _is_type_parameter_named(child.node, name)), None)
        if own is not None:
            others = [child.signature for child in type_parameters.children if child is not own]
            remaining = f"[{', '.join(others)}]" if others else ""
            self.replace(remaining, [type_parameters], include_whitespace=False, include_comments=False)
        for node in _annotation_uses(method, name, (parameter,)):
            self.replace(self_text, [node], include_whitespace=False, include_comments=False)


def _qualified_name(method: PythonRstNode) -> str:
    """Return the name of method with the name of its class in front, as in `Shape.copy`."""
    owner = method.parent.parent if method.parent else None
    match owner.node if owner else None, method.node:
        case ast.ClassDef(name=class_name), ast.FunctionDef(name=name):
            return f"{class_name}.{name}"
        case _:
            message = "a method must be a function directly in a class"
            raise ValueError(message)


def _descendants(node: PythonRstNode, skipped: tuple[PythonRstNode, ...]) -> Iterator[PythonRstNode]:
    """Yield the descendants of node, without the nodes in skipped and their descendants."""
    for child in node.children:
        if not any(child is node for node in skipped):
            yield child
            yield from _descendants(child, skipped)


def _annotations(method: PythonRstNode) -> list[ast.expr]:
    """Return the annotations of the parameters of method and its return annotation."""
    function = method.node
    if not isinstance(function, ast.FunctionDef):
        return []
    parameters = [node for node in ast.walk(function.args) if isinstance(node, ast.arg)]
    annotations = [*(parameter.annotation for parameter in parameters), function.returns]
    return [annotation for annotation in annotations if annotation is not None]


def _annotation_uses(method: PythonRstNode, name: str, skipped: tuple[PythonRstNode, ...]) -> list[PythonRstNode]:
    """Return the nodes that refer to name in the annotations of method, without those inside a node in skipped."""
    uses = [node for annotation in _annotations(method) for node in ast.walk(annotation) if _type_variable_name(node) == name]
    return [node for node in _descendants(method, skipped) if any(node.node is use for use in uses)]


def _value_arguments(node: ast.AST) -> list[ast.expr]:
    """Return the arguments of node that are values, not types: those of `Literal`, and the metadata of `Annotated`."""
    match node:
        case ast.Subscript(value=ast.Name(id="Literal") | ast.Attribute(attr="Literal"), slice=argument):
            return [argument]
        case ast.Subscript(value=ast.Name(id="Annotated") | ast.Attribute(attr="Annotated"), slice=ast.Tuple(elts=[_, *metadata])):
            return metadata
        case _:
            return []


def _metaclasses(body: Sequence[PythonRstNode]) -> set[str]:
    """Return the names in METACLASSES and those of the classes in body that inherit from one of them, also indirectly."""
    names = set(METACLASSES)
    for statement in body:
        for node in ast.walk(statement.node):
            if isinstance(node, ast.ClassDef) and any(ast.unparse(base).rpartition(".")[2] in names for base in node.bases):
                names.add(node.name)
    return names


def _is_bound_around(method: PythonRstNode, name: str) -> bool:
    """Return whether a class or function around method binds name, which then hides the name of the module."""
    node = method.parent
    while node is not None:
        if isinstance(node.node, DEFINITIONS) and any(_binds(inner, name) for inner in _scope_nodes(node.node)):
            return True
        node = node.parent
    return False


def _scope_nodes(node: ast.AST) -> Iterator[ast.AST]:
    """Yield the nodes inside node, without those inside a class or function that it holds."""
    for child in ast.iter_child_nodes(node):
        yield child
        if not isinstance(child, DEFINITIONS):
            yield from _scope_nodes(child)


def _is_type_parameter_named(node: ast.AST, name: str) -> bool:
    """Return whether node is a type parameter called name, as `T` in `[T]`, `[*T]` or `[**T]`."""
    return isinstance(node, TYPE_PARAMETERS) and node.name == name


def _own_type_parameter(function: ast.FunctionDef, name: str) -> ast.type_param | None:
    """Return the type parameter name of function, or None if function does not declare it."""
    return next((parameter for parameter in function.type_params if _is_type_parameter_named(parameter, name)), None)


def _is_plain_type_variable(function: ast.FunctionDef, name: str, declaration: ast.expr | None) -> bool:
    """Return whether name is a TypeVar without constraints and default, apart from a bound.

    That is a type parameter of function that no other type parameter uses, or else a TypeVar call declaration.
    """
    own = _own_type_parameter(function, name)
    if own is not None:
        others = [node for parameter in function.type_params if parameter is not own for node in ast.walk(parameter)]
        return isinstance(own, ast.TypeVar) and own.default_value is None and not any(_refers_to(node, name) for node in others)
    return (
        isinstance(declaration, ast.Call) and len(declaration.args) == 1 and all(keyword.arg == "bound" for keyword in declaration.keywords)
    )


def _bound(function: ast.FunctionDef, name: str, declaration: ast.expr | None) -> ast.expr | None:
    """Return the bound of name: that of the type parameter of function, or else of the TypeVar call declaration."""
    own = _own_type_parameter(function, name)
    if own is not None:
        return own.bound if isinstance(own, ast.TypeVar) else None
    if isinstance(declaration, ast.Call):
        return next((keyword.value for keyword in declaration.keywords if keyword.arg == "bound"), None)
    return None


def _import_target(body: Sequence[PythonRstNode]) -> PythonRstNode | None:
    """Return the statement of body to put an import before: the first import, or else the first statement.

    A docstring and `from __future__` imports are skipped.
    """
    statements = [
        statement
        for index, statement in enumerate(body)
        if not (index == 0 and _is_docstring(statement.node))
        and not (isinstance(statement.node, ast.ImportFrom) and statement.node.module == "__future__")
    ]
    imports = [statement for statement in statements if isinstance(statement.node, (ast.Import, ast.ImportFrom))]
    return next(iter(imports or statements), None)


def _is_docstring(statement: ast.AST) -> bool:
    """Return whether statement is a string on its own."""
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant) and isinstance(statement.value.value, str)


def _self_import(target: ast.AST) -> str:
    """Return the import of Self to put before target, separated by blank lines unless target is an import."""
    if isinstance(target, (ast.Import, ast.ImportFrom)):
        return SELF_IMPORT
    return SELF_IMPORT + ("\n\n" if isinstance(target, DEFINITIONS) else "\n")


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


def _binds(node: ast.AST, name: str) -> bool:
    """Return whether node binds name: an import, an assignment, a parameter, a type parameter, a function or a class."""
    match node:
        case ast.Import(names=aliases) | ast.ImportFrom(names=aliases):
            return any((alias.asname or alias.name.split(".")[0]) == name for alias in aliases)
        case ast.Name(id=bound, ctx=ast.Store()) | ast.arg(arg=bound):
            return bound == name
        case ast.FunctionDef(name=bound) | ast.AsyncFunctionDef(name=bound) | ast.ClassDef(name=bound):
            return bound == name
        case ast.TypeVar(name=bound) | ast.ParamSpec(name=bound) | ast.TypeVarTuple(name=bound):
            return bound == name
        case _:
            return False
