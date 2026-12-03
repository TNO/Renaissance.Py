# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Example script demonstrating parsing and visualizing C++ source with the Clang LST adapter."""

lazy import clang

from renaissance.core.model import ASTShower
from renaissance.parser_bindings.clang.libclang import ClangAdapter

adapter = ClangAdapter(clang.__file__.replace("__init__.py", "native"))
lst = adapter.parse("test/features/targets/cpp_example.cpp")

ASTShower.show_node(lst.root)
