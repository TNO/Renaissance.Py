# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Mapping of tree-sitter node kinds to the library's semantic kinds."""

from renaissance.syntax_tree.semantic_kind import SemanticKind

TREE_SITTER_KIND_MAP = frozendict(
    {  # pyright: ignore[reportCallIssue] (pyright bug with frozendict arguments: https://github.com/microsoft/pyright/issues/11742)
        # TODO(FrancescoPezzella): in Java, `module` is only a keyword, and the root `program` is unmapped:
        #  `module com.example { }` gives a TRANSLATION_UNIT keyword under a NODE root.
        #  https://github.com/TNO/Renaissance.Py/issues/478
        "module": SemanticKind.TRANSLATION_UNIT,
        "translation_unit": SemanticKind.TRANSLATION_UNIT,
        "function_definition": SemanticKind.FUNCTION,
        # No grammar in use produces this kind.
        "function_declaration": SemanticKind.FUNCTION,
        "call_expression": SemanticKind.CALL,
        "identifier": SemanticKind.NAME,
        # No grammar in use produces this kind.
        "integer_literal": SemanticKind.LITERAL,
        "string_literal": SemanticKind.LITERAL,
        "assignment_expression": SemanticKind.ASSIGNMENT,
        "binary_expression": SemanticKind.BINARY_OPERATION,
        "unary_expression": SemanticKind.UNARY_OPERATION,
        "if_statement": SemanticKind.CONDITIONAL,
        "conditional_expression": SemanticKind.CONDITIONAL,
        "for_statement": SemanticKind.LOOP,
        "while_statement": SemanticKind.LOOP,
        "return_statement": SemanticKind.RETURN,
        "return": SemanticKind.RETURN,
        "import": SemanticKind.IMPORT,
        "import_declaration": SemanticKind.IMPORT,
        "if": SemanticKind.CONDITIONAL,
        "class_declaration": SemanticKind.CLASS,
        "class_specifier": SemanticKind.CLASS,
        "for": SemanticKind.LOOP,
        "while": SemanticKind.LOOP,
        "expression_statement": SemanticKind.EXPRESSION,
        "assert_statement": SemanticKind.CONDITIONAL,
        "try_statement": SemanticKind.STATEMENT,
        "break_statement": SemanticKind.RETURN,
        "continue_statement": SemanticKind.RETURN,
        "yield": SemanticKind.EXPRESSION,
        "with": SemanticKind.LOOP,
    }
)
