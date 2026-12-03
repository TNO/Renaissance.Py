<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# recipes.examples.descendant_search

{ #codemod-recipes-examples-descendant-search }

**Stable ID:** `CODEMOD-RECIPES-EXAMPLES-DESCENDANT-SEARCH`

## Responsibility

Show how to find the matches of one pattern within the matches of another.

## Location

`src/renaissance/recipes/examples/descendant_search.py`

## Public entry points

`find_descendant_match(root, outer_pattern, inner_pattern)` returns the matches of `inner_pattern` among the nodes of each
match of `outer_pattern` in the children of `root`.

## Internal structure

One expression: `match_pattern` with the outer pattern, then `match_pattern` with the inner pattern on the nodes of each
match, flattened into one list. It is the only example that imports no parser binding.

## Validated by test modules

- `test/unit/recipes/examples/test_descendant_search.py`

## Related concepts

- [Examples](../../../user/recipes/examples/examples.md)
- [Match](../../../user/core/match/match.md)
