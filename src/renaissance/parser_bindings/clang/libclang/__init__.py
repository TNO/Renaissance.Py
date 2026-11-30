# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Clang/libclang-based parser integration for C and C++ source code."""

from renaissance.parser_bindings.clang.libclang.c_pattern_factory import CPatternFactory, CPPPatternFactory
from renaissance.parser_bindings.clang.libclang.clang_adapter import ClangAdapter
from renaissance.parser_bindings.clang.libclang.clang_ast_node import ClangASTNode, ClangTranslationUnit
from renaissance.parser_bindings.clang.libclang.clang_compilation_database import CompilationDatabase
from renaissance.parser_bindings.clang.libclang.predicates import is_clang_compound_statement, is_clang_type_reference

__all__ = [
    "CPPPatternFactory",
    "CPatternFactory",
    "ClangASTNode",
    "ClangAdapter",
    "ClangTranslationUnit",
    "CompilationDatabase",
    "is_clang_compound_statement",
    "is_clang_type_reference",
]
