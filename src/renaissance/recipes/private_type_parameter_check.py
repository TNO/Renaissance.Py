# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Recipe that drops the leading underscore from the names of PEP 695 type parameters."""

import keyword
import re
lazy from collections.abc import Sequence
lazy from pathlib import Path

from renaissance.integrations.python.ast.cst_names import expression_in_string, variables
from renaissance.integrations.python.ast.cst_node import PythonCstNode
from renaissance.recipes.python_refactoring import PythonRefactoring
from renaissance.recipes.type_parameter_rules import UnsafeReason
from renaissance.syntax_tree import ASTRewriter
from renaissance.syntax_tree.match_finder import PatternMatch, match_pattern
from renaissance.utils.ast_utils import traverse

# Each kind of parameter gets a placeholder: positional-only, with and without default, `*args`, keyword-only, with and
# without default, and `**kwargs`.
_PARAMETERS = "$$positional_only, /, $$params=$$defaults, *$$varargs, $$keyword_only=$$keyword_defaults, **$$kwargs"
DECLARATIONS = (
    f"@$$decorators\ndef $f[$$tps]({_PARAMETERS}) -> $r:\n    $$body",
    f"@$$decorators\ndef $f[$$tps]({_PARAMETERS}):\n    $$body",
    "@$$decorators\nclass $c[$$tps]($$bases, **$$kws):\n    $$body",
)
# The captures that Python evaluates outside the scope of the type parameters.
EVALUATED_OUTSIDE = ("$$decorators", "$$defaults", "$$keyword_defaults")
# A string on one line without a prefix, an escape or triple quotes, and that is not concatenated.
PLAIN_STRING = re.compile(r"""(["'])(?:(?!\1)[^\\\n])+\1""")


type _Rename = tuple[PythonCstNode, str, str]


class PrivateTypeParameterCheck(PythonRefactoring[PythonCstNode]):
    """Rename PEP 695 type parameters such as `_T` to `T`, together with every use they bind.

    Patterns find the type parameters of every `def`, `async def` and `class`, nested ones included; `referenced_by`
    gives their uses, so a module-level `_T` of the same name is left alone. A name inside a string annotation is renamed
    inside the string. The private type parameters of a definition all stay unchanged when one of them cannot be renamed
    safely.
    """

    def __init__(self, file: Path) -> None:
        """Prepare the recipe for file."""
        super().__init__(file, PythonCstNode)

    def run(self) -> None:
        """Rename the private type parameters of every definition where that is safe, then commit the result.

        Each private type parameter of each definition becomes an Outcome with its kind, and with an UnsafeReason if it
        keeps its underscore.
        """
        self.outcomes = []
        # A string can hold the type parameters of several definitions, so its renames are collected first, by offset.
        renames_at: dict[int, tuple[PythonCstNode, dict[str, str]]] = {}
        for text in DECLARATIONS:
            for match in match_pattern(self.body, self.pattern_factory.create_statements(text), contained=True):
                for node, old, new in self._renames(match):
                    renames_at.setdefault(node.offset, (node, {}))[1][old] = new
        for node, renames in renames_at.values():
            text = renames[node.name] if node.parser_kind == "Name" else _renamed_string(node, renames)
            self.replace(text, [node], include_whitespace=False, include_comments=False)
        self.commit()

    def _renames(self, match: PatternMatch) -> list[_Rename]:
        """Return each name or string to change, with the old and new name, for the definition in match; empty if that is not safe.

        Also record the Outcome of each of its private type parameters.
        """
        type_parameters = [node.children[0] for node in _captured(match, "$$tps")]
        private = [node for node in type_parameters if _name(node).startswith("_")]
        if not private:
            return []
        # TODO(FrancescoPezzella): libcst does not normalise names, so a use that spells the name in another way, such as with
        #  a full-width letter, is not in `referenced_by` and keeps its underscore.
        #  https://github.com/Instagram/LibCST/issues/1514
        new_names = {_name(node): _name(node).lstrip("_") for node in private}
        reason = self._reason_to_keep(match.nodes[0], _captured(match, *EVALUATED_OUTSIDE), type_parameters, new_names)
        for node in private:
            self.record(_name(node), reason, kind=node.parser_kind)
        if reason:
            return []
        return [(use, _name(node), new_names[_name(node)]) for node in private for use in [node.children[0], *_uses(node)]]

    def _reason_to_keep(
        self,
        definition: PythonCstNode,
        outside: Sequence[PythonCstNode],
        type_parameters: Sequence[PythonCstNode],
        new_names: dict[str, str],
    ) -> UnsafeReason | None:
        """Return why the type_parameters of definition cannot get their new_names, by old name, or None if they can.

        The nodes in outside are the parts of definition that Python evaluates outside the scope of the type parameters.
        """
        if self.has_byte_order_mark:
            return UnsafeReason.FILE_HAS_BYTE_ORDER_MARK
        old_names = set(new_names)
        final_names = [new_names.get(_name(node), _name(node)) for node in type_parameters]
        other_names = {name.lstrip("_") for name in _names_used(definition) - old_names}
        if (
            not all(new.isidentifier() and not keyword.iskeyword(new) for new in new_names.values())
            or len(set(final_names)) != len(final_names)
            or other_names & set(new_names.values())
        ):
            return UnsafeReason.NEW_NAME_NOT_FREE
        # TODO(FrancescoPezzella): libcst takes `_T` in `@d(_T)` and in `y=_T` for the type parameter of `def f[_T](x, y=_T)`.
        #  https://github.com/Instagram/LibCST/issues/1505
        if any(old_names & _names_used(node) for node in outside):
            return UnsafeReason.READ_BY_DECORATOR_OR_DEFAULT
        uses = [use for node in type_parameters if _name(node) in old_names for use in _uses(node)]
        if not all(_can_rename_in(use, old_names) for use in uses) or _has_unresolved_string(definition, old_names, uses):
            return UnsafeReason.USE_NOT_RENAMEABLE
        return None


def _captured(match: PatternMatch, *placeholders: str) -> list[PythonCstNode]:
    """Return the nodes that placeholders capture in match; a placeholder that its pattern does not have captures nothing."""
    return [node for placeholder in placeholders for node in match.expansions.get(placeholder, [])]


def _name(type_parameter: PythonCstNode) -> str:
    """Return the name of type_parameter, without its bound or stars."""
    return type_parameter.children[0].name


def _uses(type_parameter: PythonCstNode) -> list[PythonCstNode]:
    """Return each name and string that uses type_parameter."""
    return [reference.node for reference in type_parameter.referenced_by]


def _names_used(node: PythonCstNode) -> set[str]:
    """Return the names of the variables in node, and of those in a string that holds an expression, such as an annotation."""
    names = {variable.name for variable in variables(node)}
    expressions = (expression_in_string(part) for part in traverse(node))
    return names.union(*(_names_used(expression) for expression in expressions if expression))


def _can_rename_in(use: PythonCstNode, names: set[str]) -> bool:
    """Return whether names can be renamed in use: a name, or a plain one-line string that holds an expression.

    The expression must not bind one of names itself, as a lambda can, nor hold another string that uses one of them.
    """
    if use.parser_kind == "Name":
        return True
    expression = expression_in_string(use) if PLAIN_STRING.fullmatch(use.signature) else None
    if expression is None:
        return False
    same_names = [variable for variable in variables(expression) if variable.name in names]
    is_bound_inside = any(variable.references or _is_parameter(variable) for variable in same_names)
    return not is_bound_inside and not _has_unresolved_string(expression, names, [])


def _is_parameter(variable: PythonCstNode) -> bool:
    """Return whether variable is the name of a parameter, such as that of a lambda."""
    return variable.parent is not None and variable.parent.parser_kind == "Param"


def _has_unresolved_string(node: PythonCstNode, names: set[str], uses: Sequence[PythonCstNode]) -> bool:
    """Return whether a string in node holds an expression that uses one of names but is not in uses."""
    strings = ((part, expression) for part in traverse(node) if (expression := expression_in_string(part)))
    return any(names & _names_used(expression) and not any(use is string for use in uses) for string, expression in strings)


def _renamed_string(string: PythonCstNode, renames: dict[str, str]) -> str:
    """Return the source of string, a plain one-line string that holds an expression, with the names in renames renamed inside it."""
    expression = expression_in_string(string)
    if expression is None:
        message = f"{string.signature} does not hold an expression"
        raise ValueError(message)
    rewriter = ASTRewriter(expression)
    for variable in variables(expression):
        if variable.name in renames:
            rewriter.replace(renames[variable.name], [variable], include_whitespace=False, include_comments=False)
    quote = string.signature[0]
    return f"{quote}{rewriter.apply_to_string().removeprefix('[').removesuffix('\n]')}{quote}"
