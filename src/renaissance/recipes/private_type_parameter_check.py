# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that drops the leading underscore from the names of PEP 695 type parameters."""

import ast
import keyword
lazy from collections.abc import Sequence

from renaissance.integrations.python.ast.util import bound_names
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree.match_finder import match_pattern
lazy from renaissance.integrations.python.ast.rst_node import PythonRstNode

# Python's `ast` keeps each kind of parameter in its own list, so every list gets a placeholder: positional-only, with
# and without default, `*args`, keyword-only, with and without default, and `**kwargs`.
_PARAMETERS = "$$positional_only, /, $$params=$$defaults, *$$varargs, $$keyword_only=$$keyword_defaults, **$$kwargs"
DECLARATIONS = (
    f"@$$decorators\ndef $f[$$tps]({_PARAMETERS}) -> $r:\n    $$body",
    f"@$$decorators\ndef $f[$$tps]({_PARAMETERS}):\n    $$body",
    "@$$decorators\nclass $c[$$tps]($$bases, **$$kws):\n    $$body",
)
QUOTES = frozenset({'"', "'"})

type _Rename = tuple[PythonRstNode, str, str]


def _string_expression(string: PythonRstNode) -> ast.Expression | None:
    """Return the expression a plain one-line string literal holds, or None for any other node or no expression.

    A plain literal has no prefix, no escape and no implicit concatenation: its source is its value between quotes.
    """
    source = string.signature
    value = string.node.value if isinstance(string.node, ast.Constant) else None
    if not isinstance(value, str) or source[0] not in QUOTES or source[1:-1] != value or "\n" in value:
        return None
    try:
        return ast.parse(value, mode="eval")
    except SyntaxError:
        return None


def _names_used(node: ast.AST) -> set[str]:
    """Return the names node reads, assigns or declares `global` or `nonlocal`.

    The names inside a string that holds an expression, such as an annotation, count too.
    """
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name):
            names.add(child.id)
        elif isinstance(child, (ast.Global, ast.Nonlocal)):
            names.update(child.names)
        elif isinstance(child, ast.Constant) and isinstance(child.value, str):
            try:
                expression = ast.parse(child.value, mode="eval")
            except SyntaxError:
                continue
            names |= _names_used(expression)
    return names


def _can_rename_in(use: PythonRstNode, names: set[str]) -> bool:
    """Return whether names can be renamed in use: a name, or a plain one-line string literal that holds an expression.

    The expression must not bind one of names itself, as a lambda can, nor hold another string that uses one of them.
    """
    if use.parser_kind == "Name":
        return True
    expression = _string_expression(use)
    if expression is None:
        return False
    nodes = list(ast.walk(expression))
    bound = {name for node in nodes for name in bound_names(node)}
    nested = {name for node in nodes if isinstance(node, ast.Constant) for name in _names_used(node)}
    return not names & (bound | nested)


def _has_unresolved_string(definition: ast.AST, names: set[str], uses: Sequence[PythonRstNode]) -> bool:
    """Return whether a string in definition holds an expression that uses one of names but is not in uses."""
    strings = [node for node in ast.walk(definition) if isinstance(node, ast.Constant) and names & _names_used(node)]
    return any(not any(use.node is string for use in uses) for string in strings)


def _names_read_outside_the_type_parameters(definition: ast.AST) -> set[str]:
    """Return the names read by the decorators and parameter defaults of definition.

    Python evaluates these outside the scope of definition's type parameters.
    """
    expressions: list[ast.expr | None] = []
    if isinstance(definition, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        expressions.extend(definition.decorator_list)
    if isinstance(definition, (ast.FunctionDef, ast.AsyncFunctionDef)):
        expressions.extend([*definition.args.defaults, *definition.args.kw_defaults])
    return {name for expression in expressions if expression is not None for name in _names_used(expression)}


def _renamed_string(string: PythonRstNode, renames: dict[str, str]) -> str:
    """Return the source of string, a plain one-line string literal, with the names in renames renamed inside it."""
    source = string.signature
    expression = _string_expression(string)
    if expression is None:
        message = f"{source} is not a plain string literal that holds an expression"
        raise ValueError(message)
    names = [name for name in ast.walk(expression) if isinstance(name, ast.Name) and name.id in renames]
    # Column offsets count UTF-8 bytes; renaming the last name first keeps the offsets of the others valid.
    value = source[1:-1].encode()
    for name in sorted(names, key=lambda name: name.col_offset, reverse=True):
        start = name.col_offset
        end = name.end_col_offset
        value = value[:start] + renames[name.id].encode() + value[end:]
    quote = source[0]
    return f"{quote}{value.decode()}{quote}"


def _renames(definition: PythonRstNode, type_parameters: Sequence[PythonRstNode]) -> list[_Rename] | UnsafeReason:
    """Return each name or string to change, with the old and new name, to rename the private type_parameters of definition.

    Return why they cannot all be renamed safely instead: NEW_NAME_NOT_FREE if a new name is not a valid identifier,
    would appear twice in the brackets or is already used or bound in definition, with or without leading underscores,
    READ_BY_DECORATOR_OR_DEFAULT if an old name is read by a decorator or parameter default, and USE_NOT_RENAMEABLE if a
    use cannot be rewritten or a string that `referenced_by` does not list holds an old name.
    """
    declared = [type_parameter.children[0] for type_parameter in type_parameters]
    new_names = {name.name: name.name.lstrip("_") for name in declared if name.name.startswith("_")}
    if not new_names:
        return []
    names_bound = {name for node in ast.walk(definition.node) for name in bound_names(node)}
    other_names = (_names_used(definition.node) | names_bound) - set(new_names)
    final_names = [new_names.get(name.name, name.name) for name in declared]
    if (
        not all(new.isidentifier() and not keyword.iskeyword(new) for new in new_names.values())
        or len(set(final_names)) != len(final_names)
        or set(new_names.values()) & {name.lstrip("_") for name in other_names}
    ):
        return UnsafeReason.NEW_NAME_NOT_FREE
    if set(new_names) & _names_read_outside_the_type_parameters(definition.node):
        return UnsafeReason.READ_BY_DECORATOR_OR_DEFAULT
    private = [(name, [reference.node for reference in name.referenced_by]) for name in declared if name.name in new_names]
    uses = [use for _, name_uses in private for use in name_uses]
    if not all(_can_rename_in(use, set(new_names)) for use in uses) or _has_unresolved_string(definition.node, set(new_names), uses):
        return UnsafeReason.USE_NOT_RENAMEABLE
    return [(node, name.name, new_names[name.name]) for name, name_uses in private for node in [name, *name_uses]]


class PrivateTypeParameterCheck(PythonRefactoring):
    """Rename PEP 695 type parameters such as `_T` to `T`, together with every use they bind.

    Patterns find the type parameters of every `def`, `async def` and `class`, nested ones included; `referenced_by`
    gives their uses, so a module-level `_T` of the same name is left alone. A name inside a string annotation is renamed
    inside the string. The private type parameters of a definition all stay unchanged when one of them cannot be renamed
    safely.
    """

    def run(self) -> None:
        """Rename the private type parameters of every definition where that is safe, then commit the result.

        Each private type parameter of each definition becomes an Outcome with its kind, and with an UnsafeReason if it
        keeps its underscore.
        """
        self.outcomes = []
        # A string can hold the type parameters of several definitions, so its renames are collected first, by offset.
        renames_at: dict[int, tuple[PythonRstNode, dict[str, str]]] = {}
        for text in DECLARATIONS:
            for match in match_pattern(self.body, self.pattern_factory.create_statements(text), contained=True):
                type_parameters = match.expansions["$$tps"]
                renames = _renames(match.nodes[0], type_parameters)
                reason = renames if isinstance(renames, UnsafeReason) else None
                self.outcomes += [
                    Outcome(type_parameter.children[0].name, changed=reason is None, reason=reason, kind=type(type_parameter.node).__name__)
                    for type_parameter in type_parameters
                    if type_parameter.children[0].name.startswith("_")
                ]
                for node, old, new in [] if isinstance(renames, UnsafeReason) else renames:
                    renames_at.setdefault(node.offset, (node, {}))[1][old] = new
        for node, renames in renames_at.values():
            text = renames[node.name] if node.parser_kind == "Name" else _renamed_string(node, renames)
            self.replace(text, [node], include_whitespace=False, include_comments=False)
        self.commit()
