# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Maps from the node types of `ast` and LibCST to semantic kinds, and from `ast` node types to operators."""

from renaissance.syntax_tree.semantic_kind import SemanticKind

PYTHON_OPERATOR_MAP = frozendict(
    {  # pyright: ignore[reportCallIssue] (pyright bug with frozendict arguments: https://github.com/microsoft/pyright/issues/11742)
        "AnnAssign": "=",
        "Assert": "assert",
        "Assign": "=",
        "AsyncFor": "for",
        "AsyncFunctionDef": "function",
        "AsyncWith": "with",
        "AugAssignAdd": "+=",
        "Break": "break",
        "Call": "def",
        "ClassDef": "class",
        "Continue": "continue",
        "For": "for",
        "FunctionDef": "function",
        "If": "if",
        "Import": "import",
        "ImportFrom": "import",
        "Match": "match",
        "Pass": "pass",
        "Try": "try",
        "TryStar": "try",
        "While": "while",
        "With": "with",
    }
)

_COMMON_KIND_MAP = frozendict(
    {  # pyright: ignore[reportCallIssue] (pyright bug with frozendict arguments: https://github.com/microsoft/pyright/issues/11742)
        "Module": SemanticKind.TRANSLATION_UNIT,
        "FunctionDef": SemanticKind.FUNCTION,
        "ClassDef": SemanticKind.CLASS,
        "Call": SemanticKind.CALL,
        "Name": SemanticKind.NAME,
        "Attribute": SemanticKind.ATTRIBUTE,
        "Assign": SemanticKind.ASSIGNMENT,
        "AnnAssign": SemanticKind.ASSIGNMENT,
        "AugAssign": SemanticKind.ASSIGNMENT,
        "NamedExpr": SemanticKind.ASSIGNMENT,
        "If": SemanticKind.CONDITIONAL,
        "IfExp": SemanticKind.CONDITIONAL,
        "For": SemanticKind.LOOP,
        "While": SemanticKind.LOOP,
        "Return": SemanticKind.RETURN,
        "Import": SemanticKind.IMPORT,
        "ImportFrom": SemanticKind.IMPORT,
        "Assert": SemanticKind.CONDITIONAL,
        "With": SemanticKind.LOOP,
        "Raise": SemanticKind.RETURN,
        "Break": SemanticKind.RETURN,
        "Continue": SemanticKind.RETURN,
        "Pass": SemanticKind.STATEMENT,
        "Try": SemanticKind.STATEMENT,
        "TryStar": SemanticKind.STATEMENT,
        "TypeAlias": SemanticKind.STATEMENT,
        "Expr": SemanticKind.EXPRESSION,
        "Await": SemanticKind.EXPRESSION,
        "Yield": SemanticKind.EXPRESSION,
        "Global": SemanticKind.GLOBAL,
        "Nonlocal": SemanticKind.NONLOCAL,
        "Match": SemanticKind.STATEMENT,
    }
)

PYTHON_AST_KIND_MAP = _COMMON_KIND_MAP | {
    "AsyncFor": SemanticKind.LOOP,
    "AsyncFunctionDef": SemanticKind.FUNCTION,
    "AsyncWith": SemanticKind.LOOP,
    "BinOp": SemanticKind.BINARY_OPERATION,
    "BoolOp": SemanticKind.BINARY_OPERATION,
    "Compare": SemanticKind.BINARY_OPERATION,
    "Constant": SemanticKind.LITERAL,
    "Delete": SemanticKind.STATEMENT,
    "UnaryOp": SemanticKind.UNARY_OPERATION,
    "YieldFrom": SemanticKind.EXPRESSION,
    "arg": SemanticKind.PARAMETER,
}

PYTHON_CST_KIND_MAP = _COMMON_KIND_MAP | {
    "BinaryOperation": SemanticKind.BINARY_OPERATION,
    "BooleanOperation": SemanticKind.BINARY_OPERATION,
    "Comparison": SemanticKind.BINARY_OPERATION,
    "ConcatenatedString": SemanticKind.LITERAL,
    "Del": SemanticKind.STATEMENT,
    "Float": SemanticKind.LITERAL,
    "FormattedString": SemanticKind.LITERAL,
    "Imaginary": SemanticKind.LITERAL,
    "Integer": SemanticKind.LITERAL,
    "LazyImport": SemanticKind.IMPORT,
    "LazyImportFrom": SemanticKind.IMPORT,
    "Param": SemanticKind.PARAMETER,
    "SimpleString": SemanticKind.LITERAL,
    "UnaryOperation": SemanticKind.UNARY_OPERATION,
}
