<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Parser and AST modules

{ #codemod-parser-and-ast }

**Stable ID:** `CODEMOD-PARSER_AND_AST`

## Adding a parser integration

A parser integration adapts an external syntax tree to the structural node contract used by Renaissance.
The integration belongs in its own directory:

```text
src/renaissance/integrations/<parser>/
test/<parser-or-language>/
```

Keep parser-specific code inside that directory.
Generic matching, traversal, rewriting, and refactoring code should depend on the node protocol rather than on parser classes.

## Current status

Renaissance provides reusable mechanisms, not a universal parser abstraction.
Parser adapters choose their own parsing, source-span, trivia, navigation, and reparsing implementations.

### Shared facilities

- An adapter that satisfies `NodeProtocol` can use generic traversal, finding, and matching.
- An adapter whose nodes also satisfy `Rewritable` can use the shared `ASTRewriter`.
- `SemanticKind` is optional.
  It is a coarse convenience for broad searches, diagnostics, and tests; recipes may instead use `parser_kind` or parser-local predicates.

### Adapter responsibilities

Each adapter owns its parsing and reparsing, node construction and navigation helpers, source-span calculation,
comment and whitespace handling, and any reference or data-flow analysis it provides.
Renaissance does not require a shared parser factory, trivia model, reference model, or navigation API.

### Recipes

Renaissance shares transformation mechanisms across adapters, but recipes normally select and generate language- or parser-specific code.
Validate a recipe against the source and trivia behavior of the selected adapter.

## Node contract

Every adapted node must expose the fields consumed by `NodeProtocol`:

```python
parser_kind: str
semantic_kind: SemanticKind
properties: Mapping[str, Any]
parent: NodeProtocol | None
children: Sequence[NodeProtocol]
signature: str
name: str
```

The core protocol is the minimum contract for traversal and matching.
It allows a node to participate in generic finding and matching, but does not make that node a source-text rewrite target.

`ASTRewriter` is shared across integrations.
It accepts nodes satisfying its separate `Rewritable` protocol:

```python
offset: int
end_offset: int
extended_end_offset: int
filename: str
text: str
parent: Rewritable | None
children: Sequence[Rewritable]
```

The rewriter uses `parent` and `children` to find the edits inside a node.
Adapters may also provide navigation helpers such as `root`, `next_sibling`, and `preceding_sibling` for their own recipes.

To use one node in the complete workflow, it must satisfy both protocols and its source locations must address the same original source
as the root passed to `ASTRewriter`:

```text
parse with a backend-specific factory
-> receive a node satisfying NodeProtocol
-> find and match generically
-> select a node also satisfying Rewritable
-> collect edits with ASTRewriter
-> apply edits using that backend's source-span and trivia semantics
-> reparse with that backend's factory
```

The shared rewriter does not prescribe how an adapter derives source spans, preserves comments and whitespace, or reparses source.
Each adapter supplies those behaviors individually.
Reference and data-flow collections (`references`, `referenced_by`) are also parser-specific
because not every parser can provide the same analysis.
Keep the original parser node available when callers need parser-specific data.
The Python CST adapter resolves them with libcst's scope analysis, which also finds names used inside string annotations.
An annotation or type hint written above a definition in the same scope still refers to it, since it is evaluated lazily.
The Python RST adapter takes the same references from the CST adapter, matching nodes by byte offset:
ask a definition's `Name` child for `referenced_by`, and a use for `references`.
A use inside a string annotation is the whole string.
A binding without a `Name` node, such as an import or an `except ... as` name, has no references on the RST adapter.

The native Python `ast.AST` adapter is a lightweight structural adapter and does not preserve source trivia in the same way
as the lossless Python RST/CST adapters.
Use the lossless adapter when source-preserving rewriting is needed.
`PythonRefactoring` parses with the RST adapter by default; pass `node_class=PythonCstNode` to use the CST adapter instead.
Patterns work on both.

The RST adapter adds nodes that `ast` does not have: an `ImplicitNode` for a list field such as `body`,
and an `ImportFromModule` for the module of a `from` import, leading dots included
(`..m` in `from ..m import y`), with `module` and `level` as its properties.
The name of a `def`, `async def`, `class`, parameter or type parameter is its first child, a `Name` node positioned on the name,
instead of a `name` or `arg` property.

On the CST adapter, `properties` holds the values a node has itself, such as the identifier of a `Name` or the `star` of an argument.
A number or string has its evaluated value, so `'a'` and `"a"` are equal.
The text in an f-string or t-string is not evaluated; the `prefix` of the string tells whether it is raw.
Layout, such as whitespace and quotes, is not a property, except where the string keeps it:
the expression in `f"{x = }"` and in any t-string has its source as `text`.
The `name` of a node is the identifier it consists of or declares.
The `signature` of an argument, or another item of a list, ends before its comma, except in `x[a,]`, where the comma makes a tuple.
That of a statement is its source text, so it keeps its indentation.

The CST adapter has the statements of a module or body as its children, as `ast` has: libcst's `SimpleStatementLine` is not a node.
A statement holds the comment lines and blank lines above it as its first children, and the end of its line, its comment included,
as its last children.
The first and last statement of a module or body also hold the layout at its start and end.
The `signature` of a statement ends before its semicolon.
A body on one line and an indented body both have the parser kind `BaseSuite`, their base class in libcst.
A concatenated string without expressions, as in `'a' 'b'`, has the parser kind `SimpleString`, so it equals `'ab'`.
An `async` statement has the parser kind that `ast` gives it, such as `AsyncFunctionDef`.

An `ImplicitNode` has position 0, except the `type_params` of a `def`, `async def`, `class` or `type` statement: it spans the brackets
(`[T, U]`), so a rewrite can replace or remove the type parameters as one continuous text segment.

## Classify nodes

`parser_kind` preserves the exact spelling supplied by the parser.
Map that spelling to the shared vocabulary in a map for that parser only, even when two parsers read the same language:

```python
PARSER_KIND_MAP = {
    "function_definition": SemanticKind.FUNCTION,
    "call_expression": SemanticKind.CALL,
}

self.parser_kind = parser_node.kind
self.semantic_kind = PARSER_KIND_MAP.get(self.parser_kind, SemanticKind.NODE)
```

`semantic_kind` is an optional, coarse shared vocabulary.
Use it for broad searches, stable display labels, and cross-adapter tests where the shared concept is useful.
It is not a universal language taxonomy and does not make recipes or replacement text portable.
Use `parser_kind` or a parser-local predicate whenever a recipe depends on exact grammar or parser behavior.
Do not create a shared nominal class for a parser-only concept.

## Use predicates

Use a parser-local predicate when several parser spellings represent one adapter concept,
or when the condition combines multiple node fields:

```python
TYPE_REFERENCE_KINDS = frozenset({"TypeRef", "TYPE_REF"})


def is_parser_type_reference(node: NodeProtocol) -> bool:
    return node.parser_kind in TYPE_REFERENCE_KINDS
```

Patterns are not node classifications.
Represent one-node and all-node placeholders with `PatternKind.MATCH_ONE` and `PatternKind.MATCH_ALL`.

The binding recognises the placeholders once, when it creates the pattern.
Several nested nodes can have only the placeholder as code: on the CST adapter, `$$a` in `f($$a)` is an `Arg` with a `Name` in it.
`placeholders_in` then chooses the outermost node that fits, here the `Arg`, so `$$a` captures whole arguments.
The `**` in `**$$kws` and the `@` in `@$$d` belong to the captured node too: `$$kws` captures `k=1` and `**options`.
The `$a` in `f($a)` is the value of the argument.
A `$` placeholder that occurs in different kinds of nodes, such as a parameter and its use, is the name itself.

The binding also decides what a `$` placeholder may stand for: the matcher asks the `accepts` method of the pattern node, if it has one.

## Equality and display

A node keeps Python's identity `==`, so `in`, `list.index` and dictionary keys find the node itself.
A `NodeComparer` compares two nodes structurally: equal nodes have the same parser kind,
equal relevant `properties` and equal relevant children.
The binding decides which properties and children are relevant; for `ast`, all of them are:

```python
RST_NODE_COMPARER = NodeComparer(
    is_relevant_property=lambda _name: True,
    is_relevant_node=lambda _node: True,
)
```

The comparer uses the exact parser kind, because different constructs can share a semantic kind:
`yield x` and `yield from x` are both `SemanticKind.EXPRESSION`.
The names of a `global` or `nonlocal` statement must be compared too.

`CST_NODE_COMPARER` skips the children that only lay out the code: whitespace, comments, line ends, commas, semicolons and brackets.
Code that differs only in layout is then equal, as on `ast`.
A comma or colon that changes the meaning stays relevant: `x[a,]` indexes with a tuple,
and the place of the colon tells `x[1:]` from `x[:1]`.
The `text` property tells `f"{x=}"` from `f"{x = }"`, which give different strings.

`CST_NODE_COMPARER` also puts children that belong together in a group, a `PythonCstGroup`, because `ast` keeps them in separate lists:

- the decorators and the type parameters of a definition;
- the positional and the keyword arguments of a call or a class;
- each kind of parameter, and the default values;
- the dots and the name of the module in a `from` import;
- the statements of an `else`, where an `elif` is one `if` statement.

A group without children is still there, so `[$$tps]` matches a function without type parameters, and `f($$a)` does not match `f(k=1)`.
Groups exist only in the comparison: the `children` and `parent` of a `PythonCstNode` never contain one.
A placeholder can capture a group, such as the module `..m`, and a rewrite can replace it.
An edit inside a group is kept when a replacement text uses that placeholder.

The matcher reads the comparer from the `comparer` attribute of a pattern node.
It skips the irrelevant properties and children of both the pattern and the code, and checks a repeated placeholder with the comparer.
Without a comparer, everything is relevant.
Give the nodes of a new parser a comparer that ignores properties such as positions, which differ between a pattern and the code it matches:

```python
LST_NODE_COMPARER = NodeComparer(
    is_relevant_property=lambda name: name not in IRRELEVANT_PROPS,
    is_relevant_node=lambda _node: True,
)
```

A rewrite keeps the irrelevant nodes inside the code that a placeholder binds.
A `$$x` placeholder binds the code from its first to its last relevant node.

Tree-sitter and Clang nodes must use identity `==` too.

Normal AST display is semantic-first.
Developer diagnostics can request exact parser labels with:

```python
ASTShower.get_node(node, display_parser_kind=True)
```

## Required tests

Add focused tests for:

- parser metadata and semantic mappings
- unknown parser kinds
- structural comparison
- parser-local predicates
- matching and `PatternKind` placeholders
- source ranges, comments, and whitespace
- rewriting, when supported
- references, when supported
- default and parser-detail display modes

Use the existing backend tests as the primary contract examples.
Cross-backend tests establish the `NodeProtocol` matching contract; rewrite, trivia,
and reparse behavior remain tests and responsibilities of the selected adapter.

## Clang prerequisites

The repository has two independent Clang backends, and they obtain Clang in different ways:

| Backend            | Needs                           | Obtained from                                          |
| ------------------ | ------------------------------- | ------------------------------------------------------ |
| `ClangASTNode`     | the `libclang` library          | the pinned `libclang-ng` wheel, installed by `uv sync` |
| `ClangJsonASTNode` | the `clang` or `clang++` driver | an LLVM installation on the machine                    |

`ClangASTNode` works without extra setup: `clang_ast_node.py` points libclang at the bundled native library,
so its version is pinned by `pyproject.toml` and is identical on every machine.

`ClangJsonASTNode` runs the compiler driver as a subprocess,
because `-Xclang -ast-dump=json` is a frontend action that the library API does not expose.
That driver is not part of the Python dependencies and must be installed separately.
Without it, every `clang_json` test fails.

### Determine the required version

Both backends are compared against the same expectations in the cross-backend tests,
so the driver should have the same LLVM major version as the bundled library.
The bundled version is the one pinned in `pyproject.toml`.
Print the LLVM version it corresponds to by running this command from the project directory (the folder containing `pyproject.toml`):

```powershell
uv run python -c "from importlib.metadata import version; print('.'.join(version('libclang-ng').split('.')[:3]))"
```

The `libclang-ng` version has four components, such as `22.1.4.2`.
The first three are the LLVM version, `22.1.4` in this example, and the fourth is the wheel build number.

### Install that version

Installing software, especially with administrator or `sudo` rights, gives it full control over your system.
Only download from the official pages below, and read any script before running it with `sudo`.

Install that version from its LLVM release page, `https://github.com/llvm/llvm-project/releases/tag/llvmorg-<version>`,
for example [LLVM 22.1.4](https://github.com/llvm/llvm-project/releases/tag/llvmorg-22.1.4).
It offers downloads for Windows, Linux, and macOS, each with a signature, and describes how to verify a download with it.
Make sure the `bin` folder of the installation is on `PATH`, or point `RENAISSANCE_CLANG` at the driver as described below.

A package manager can be used instead, as long as it installs the same major version.
Things to know about the common ones:

- winget (`LLVM.LLVM`) needs the version exactly as published, such as `22.1.4`; `winget show LLVM.LLVM --versions` lists them.
  Like the installer from the release page, it installs into `C:\Program Files\LLVM`, which needs administrator rights,
  and does not add `C:\Program Files\LLVM\bin` to `PATH`.
- [apt.llvm.org](https://apt.llvm.org/), for Debian, Ubuntu, and WSL,
  takes the major version and installs version-suffixed binaries such as `clang-22`,
  while `clang` remains the usually older distribution version.
- Homebrew has versioned formulas such as `llvm@22`.

Open a new terminal afterwards, so that the updated `PATH` is picked up,
and check that the driver is reachable and reports the expected version:

```powershell
clang --version
```

When `clang` is not recognized even though the install succeeded, its `bin` folder is not on `PATH`.
Either add it, or point `RENAISSANCE_CLANG` at the driver as described below.

### Select a specific driver

The driver is resolved in this order:

1. the first entry of `extra_args`, when it names a clang executable
1. the path passed to `ClangJsonASTNode.set_compiler_path()`
1. the `RENAISSANCE_CLANG` environment variable
1. `clang`, or `clang++` for C++, found on `PATH`

When none of these resolves to an executable driver, parsing raises `FileNotFoundError` describing these options,
rather than failing inside the subprocess call.

Set `RENAISSANCE_CLANG` when `PATH` does not already point at the intended driver.
This is the normal case on Windows, where the installer leaves `PATH` alone, and on Linux,
where the LLVM apt repository installs `clang-22` while `clang` remains the distribution version:

```bash
export RENAISSANCE_CLANG=/usr/bin/clang++-22
```

```powershell
$env:RENAISSANCE_CLANG = "C:/Program Files/LLVM/bin/clang++.exe"
& $env:RENAISSANCE_CLANG --version
```

The major version of the resolved driver is compared with the pinned `libclang-ng` version,
and a mismatch raises a warning such as `clang++ is LLVM 18 while libclang is pinned to LLVM 22; the ASTs may differ.` Only the major
version is compared, so any `22.x` driver satisfies a `22.1.4` pin.
No warning means the versions agree.

## Validation

Run the repository checks with the parser's optional dependencies installed:

```powershell
uv run pytest ./test
uv run pytest ./features
uv run ruff check ./src ./test ./tools ./features
uv run pyright ./src ./test ./tools ./features
uv run mkdocs build --strict
```

The Clang backends additionally require the setup described in [Clang prerequisites](#clang-prerequisites).
