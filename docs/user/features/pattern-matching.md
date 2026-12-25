<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Pattern matching

{ #feature-pattern-matching }

**Stable ID:** `FEATURE-PATTERN-MATCHING`

## User-facing summary

The system supports sequence-based, kind-based, and structural matching with placeholders and controllable matching criteria.

## Related concepts

- [Matching](../concepts/matching.md)

## Related images

- Local image directory: [pattern-matching-images/](pattern-matching-images/README.md)

## MISC

## Scenario: Python parser backends

- Python patterns match on `PythonRstNode` and on `PythonCstNode`.
  Parse the pattern and the code with the same `PythonFactory`.
- `$x` stands for one item without a `*`, a `**`, a keyword or a default.
  `f($a)` does not match `f(k=1)` or `f(*a)`, and `def f($p): pass` does not match `def f(a=1): pass` or `def f(*a): pass`.
  An annotation is allowed.
- Write the other forms in the pattern: `f(*$a)`, `def f($p=$d): pass` and `def f(*$p): pass`.
- `f($$a)` matches any number of positional arguments, also `*a`, but no keyword arguments.
- `create_kwargs` makes patterns for `PythonRstNode` only.
- `create_decorators` makes a pattern for a list of decorators on `PythonRstNode`, and for one decorator on `PythonCstNode`.
- An `elif` matches as an `if` inside an `else`: `$$b` in `if $c: $$a` with `else: $$b` captures the whole `elif`.

## Scenario: Matches inside a match

- A search returns either only the outermost matches or every match, also those inside another match.
- By default, `match_pattern` and `find_all`, also on `MatchFinder`, return only the outermost matches: `def $f($$args):` finds `outer`,
  not the `inner` defined in its body.
- The default is faster, as it does not search inside a match.
  It also prevents unnecessary changes: a change to an inner match is ignored when the outer match is replaced.
- With `contained=True`, they return every match, each one after the match that contains it: `outer`, then `inner`.
  With several patterns, `find_all` returns the matches pattern by pattern, so this order holds only within a pattern.
- A match inside another match lies completely within it, so the two never partly overlap.
  When both are replaced separately, the inner replacement is a dominated change and is ignored,
  see [Rewrite semantics](../concepts/rewrite-semantics.md#particular-combinations).
- A find-and-replace also rewrites the matches inside the code captured by a placeholder, so both the outer and the inner match change,
  see [issue 100](https://github.com/TNO/Renaissance.Py/issues/100).

## Scenario: Independent of layout (whitespaces)

## Scenario: Independent of comments

Three cases

1. absent in pattern, present in code
1. present in pattern, absent in code
1. present in pattern, present in code, yet different content

## Scenario: Support of placeholders

- Placeholders are AST Nodes
- Support of explicit and implicit placeholders
- A `$x` placeholder for an optional part matches only code that has that part: `import $m as $alias` does not match `import os`,
  and `except $e as $n:` does not match `except E:`.
- A placeholder used twice matches only structurally equal code: `g($x, $x)` matches `g(f(1), f(1))`, not `g(f(1), f(1, 2))`.

## Scenario: Placeholders for type parameters

- `[$$tps]` in `def $f[$$tps]($$args) -> $r:` or `class $c[$$tps]($$bases):` matches any number of type parameters
  (`TypeVar`, `ParamSpec` and `TypeVarTuple`).
- `[$t]` matches one `TypeVar` without a bound or a default, and captures its name as an AST node.
  `[$t: $b]`, `[**$p]` and `[*$ts]` do the same for a `TypeVar` with a bound, a `ParamSpec` and a `TypeVarTuple`.
- Each type parameter captured by `[$$tps]` is an AST node.
- A type parameter written in the pattern, such as `[T]`, matches only that name.
- A placeholder used in a type parameter and again elsewhere matches only the same name:
  `def $f[$t]($s: $t) -> $t:` matches `def copy[T](self: T) -> T:`, not `def copy[T](self: U) -> T:`.

## Scenario: Placeholders for the name of a function or class

- `$f` in `def $f` or `async def $f`, and `$c` in `class $c`, captures the name as an AST node.
- `def $f` also matches an `async def`.
- A placeholder used in a name and again elsewhere matches only the same name:
  `class $c:\n    def $f(self) -> $c:` matches `class Shape:` with `-> Shape`, not `class Other:` with `-> Shape`.

## Scenario: Placeholders for keyword arguments

- `**$$kws` in `class $c($$bases, **$$kws):` or `f($$args, **$$kws)` matches any number of keyword arguments of a class
  or a call, named (`metaclass=M`) or unpacked (`**options`), and captures each one as an AST node.
- A single keyword argument written with placeholders, such as `$kw=$v`, matches exactly one named keyword argument,
  not an unpacked one such as `**options`.
- `$$names=$$values` in a call also matches exactly one keyword argument, since a keyword argument has one name and one value.
  Use `**$$kws` to match any number.

## Scenario: Placeholders for imported names

- `$$names` in `import $$names` or `from $module import $$names` matches any number of imported names, with or without `as`,
  and captures each one as an AST node: `numpy as np`, or `b` and `c as d`.
- An alias written in the pattern, as in `import $m as np`, matches only that alias.
- `$module` in `from $module import $$names` matches the module with its leading dots, and captures it as an AST node: `a.b`, `.`,
  `.m` or `..m`.
- Dots written in the pattern match only that relative import: `from .$m import $n` matches `from .m import y`,
  and `from . import $n` matches `from . import x`.

## Scenario: Placeholders for the parameters of a function

- Python keeps each kind of parameter in its own list, so a pattern names one placeholder per kind:
  `def $f($$positional_only, /, $$params=$$defaults, *$$varargs, $$keyword_only=$$keyword_defaults, **$$kwargs):` matches every function,
  whatever kinds of parameters it has.
- `$$params=$$defaults` matches any number of parameters of its kind, with or without a default value.
  `$$params` captures each parameter, and `$$defaults` only the default values that are present: `a`, `b` and `1` for `def f(a, b=1):`.
- `$$args` alone, as in `def $f($$args):`, matches only positional-or-keyword parameters without a default value.
  What a lone `$$args` should match is open in [issue 22](https://github.com/TNO/Renaissance.Py/issues/22).
- `$a` alone, as in `def $f($a):`, captures a whole parameter, with its annotation: `x: int`.
- In `$a: int`, `$a` captures the parameter's name as an AST node, and the annotation must match:
  `def $f($a: int):` matches `def f(x: int):`, not `def f(x: str):` or `def f(x):`.

## Scenario: Robustness for occurrence of implicit placeholders

- in strings, e.g. `"$X"`
- in comments, e.g., `/* $X */`.

## Scenario: Multiple occurrences of placeholders

- Equivalent AST nodes
- Access to all occurrences

## Scenario: Multiple assignments of placeholders

- E.g., in patterns like `$f($$before, $arg, $$after)`

## Legality of match-patterns

For exact matching, we currently accept all patterns.
In other words, no illegal `match` pattern exists.

-------------------------------------------------

1. Match functionality

    1. Elementary matching - "symbols with symbols" - representations of integers, characters, etc.
    1. Basic matching - "code with code" - with(out) comment, with white spaces - note: python is sensitive for indentation
    1. Single placeholder - "pattern with code" - pattern has only one instance of a single placeholder
    1. Multi placeholder - "pattern with code" - pattern has only one instance of a multi placeholder
    1. different placeholders - "pattern with code" with different placeholders (each placeholder occurs only once & only single assignment)
    1. constraint / recurring placeholder - "pattern with code" with single placeholder that occurs multiple times
    1. patterns with multi placeholders that can have multiple assignments
    1. mixed
