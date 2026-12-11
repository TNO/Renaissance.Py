<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Tree-sitter integration

This package parses C++ and Java with [tree-sitter](https://tree-sitter.github.io/tree-sitter/) into an `LST` of
`LSTNode`s, on which the generic matcher and rewriter work.
The grammars are the dependencies `tree-sitter-cpp` and `tree-sitter-java`, which `uv sync` installs.

## Modules

- `adapter.py`: `TreeSitterAdapter` parses source code with a grammar and converts the parse tree into an `LST`.
- `lst.py`: `LST` and `LSTNode`.
- `kinds.py`: `TREE_SITTER_KIND_MAP`, from tree-sitter node kinds to `SemanticKind`s.
- `factory.py`: `TreeSitterPatternFactory` builds patterns with `$x` and `$$x` placeholders.
- `extractor.py`: `Extractor` finds patterns in code; `JavaCodeGraphExtractor` and `CppCodeGraphExtractor` build a
  graph of files, functions and calls.
- `visualizer.py`: `LstVisualizer` renders an `LST` as a Mermaid diagram.

## Example

```python
import tree_sitter_cpp

from renaissance.integrations.tree_sitter.adapter import TreeSitterAdapter
from renaissance.integrations.tree_sitter.extractor import Extractor
from renaissance.integrations.tree_sitter.factory import TreeSitterPatternFactory

factory = TreeSitterPatternFactory(TreeSitterAdapter(tree_sitter_cpp))
matches = Extractor(factory, ["$f($x);"]).run("foo(1);")
```

## Clang

`ClangAdapter` in `integrations/clang/clang_adapter.py` builds the same `LST` with libclang, which resolves includes
and expands macros. libclang comes with the `libclang-ng` dependency.

```python
from renaissance.integrations.clang.clang_adapter import ClangAdapter

lst = ClangAdapter().parse("features/targets/cpp_example.cpp")
print(lst.root.kind_key)
```
