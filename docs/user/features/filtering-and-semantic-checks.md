<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Filtering and semantic checks

{ #feature-filtering-and-semantic-checks }

**Stable ID:** `FEATURE-FILTERING-SEMANTIC-CHECKS`

## MISC

1. filtering

    1. Based on type, e.g., is Boolean expression?
    1. Variables written/read in code snippets
        (a.k.a. frame and footprint) and their intersections to determine side effects and interactions.
    1. Outside a marked area, i.e., to focus later transformations / simplifications on the areas
       where an earlier transformation took place.
       Yet see [Rewriter-Ada issue #5](https://github.com/TNO/Rewriters-Ada/issues/5) for challenges.
    1. Based on location, e.g., to exploit an analysis of another tool, such as compiler, linter, or type checker.
