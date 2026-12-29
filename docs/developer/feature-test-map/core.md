<!--
Copyright (C) 2024-2026 TNO

Licensed under the terms specified in the LICENSE file in the root directory
of this repository, also available at:
https://github.com/TNO/Renaissance.Py/blob/main/LICENSE
-->

# Core feature ↔ test mappings

## 1. Pattern matching

- **Feature:** [Pattern matching](../../user/features/pattern-matching.md)
- **Test file(s):**
    - `test/syntax_tree/test_match_finder.py`
    - `test/syntax_tree/test_match_finder_multi_assignments.py`
    - `test/syntax_tree/test_match_finder_relevance.py`
    - `test/syntax_tree/test_match_tree.py`
    - `test/syntax_tree/test_match_dict.py`
    - `test/syntax_tree/test_pattern_match.py`
    - `test/syntax_tree/test_pattern_kind.py`
    - `test/syntax_tree/test_node_comparer.py`
    - `test/python/ast/test_python_matcher.py`
    - `test/python/ast/test_python_node_comparer.py`
    - `test/python/ast/test_python_pattern_absent_parts.py`
    - `test/python/ast/test_python_pattern_backends.py`
    - `test/python/ast/test_python_pattern_definition_names.py`
    - `test/python/ast/test_python_pattern_factory.py`
    - `test/python/ast/test_python_pattern_imports.py`
    - `test/python/ast/test_python_pattern_parameters.py`
    - `test/python/ast/test_python_pattern_type_parameters.py`
    - `test/python/ast/test_python_pattern_keywords.py`
    - `test/python/ast/test_python_pattern_contained.py`
    - `test/c_cpp/test_c_match_finder.py`
- **Code file(s):** `src/renaissance/syntax_tree/match_finder.py`, `src/renaissance/syntax_tree/node_comparer.py`,
  `src/renaissance/syntax_tree/pattern_kind.py`, `src/renaissance/integrations/python/ast/factory.py`,
  `src/renaissance/integrations/python/ast/rst_node.py`, `src/renaissance/integrations/python/ast/cst_node.py`,
  `src/renaissance/integrations/python/ast/cst_groups.py`, `src/renaissance/integrations/python/ast/cst_placeholders.py`

## 2. Rewrite semantics

- **Feature:** [Rewrite semantics](../../user/features/rewrite-semantics.md)
- **Concepts:** [Rewrite semantics](../../user/concepts/rewrite-semantics.md)
- **Test modules:** [Rewrite semantics test module](../../developer/modules/rewrite-semantics.md)
- **BDD feature file:** `features/rewrite-semantics.feature`
- **BDD steps:** `features/steps/test_rewrite_semantics.py`
- **Test file(s):**
    - `test/common/test_rewriter.py`
    - `test/syntax_tree/test_ast_rewriter.py`
    - `test/syntax_tree/test_rewrite_semantics_properties.py`
    - `test/utils/test_ast_utils.py`
- **Code files:** `src/renaissance/common/rewriter.py`, `src/renaissance/syntax_tree/ast_rewriter.py`, `src/renaissance/utils/ast_utils.py`

## 3. TYPE_CHECKING to lazy imports

- **Feature:** [TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md)
- **Code modules:** [Typing recipes](../../developer/modules/typing-recipes.md)
- **Test file(s):**
    - `test/recipes/test_type_checking_to_lazy.py`
    - `test/recipes/test_python_refactoring.py`
    - `test/recipes/test_typing_recipe_properties.py`
- **Code file(s):** `src/renaissance/recipes/type_checking_to_lazy.py`, `src/renaissance/recipes/import_edits.py`,
  `src/renaissance/recipes/type_parameter_rules.py`, `src/renaissance/recipes/outcome.py`, `src/renaissance/recipes/python_refactoring.py`,
  `src/renaissance/integrations/python/ast/cst_names.py`

## 4. Self type

- **Feature:** [Self type](../../user/features/self-type.md)
- **Code modules:** [Typing recipes](../../developer/modules/typing-recipes.md)
- **Test file(s):**
    - `test/recipes/test_self_type.py`
    - `test/recipes/test_import_edits.py`
    - `test/python/ast/test_python_cst_names.py`
    - `test/recipes/test_typing_recipe_properties.py`
- **Code file(s):** `src/renaissance/recipes/self_type.py`, `src/renaissance/recipes/import_edits.py`, `src/renaissance/recipes/outcome.py`,
  `src/renaissance/recipes/type_parameter_rules.py`, `src/renaissance/integrations/python/ast/cst_names.py`

## 5. Private type parameters

- **Feature:** [Private type parameters](../../user/features/private-type-parameters.md)
- **Code modules:** [Typing recipes](../../developer/modules/typing-recipes.md)
- **Test file(s):**
    - `test/recipes/test_private_type_parameter_check.py`
    - `test/python/ast/test_python_cst_names.py`
    - `test/recipes/test_typing_recipe_properties.py`
- **Code file(s):** `src/renaissance/recipes/private_type_parameter_check.py`, `src/renaissance/recipes/type_parameter_rules.py`,
  `src/renaissance/recipes/outcome.py`, `src/renaissance/integrations/python/ast/cst_names.py`

## 6. Orphaned type parameters

- **Feature:** [Orphaned type parameters](../../user/features/orphaned-type-parameters.md)
- **Code modules:** [Typing recipes](../../developer/modules/typing-recipes.md)
- **Test file(s):**
    - `test/recipes/test_remove_orphaned_type_parameters.py`
    - `test/project/test_python_project.py`
    - `test/project/test_project_scanner.py`
    - `test/recipes/test_typing_recipe_properties.py`
- **Code file(s):** `src/renaissance/recipes/remove_orphaned_type_parameters.py`, `src/renaissance/recipes/type_parameter_rules.py`,
  `src/renaissance/recipes/type_variable_declarations.py`, `src/renaissance/recipes/outcome.py`,
  `src/renaissance/project/python_project.py`, `src/renaissance/project/project_scanner.py`

## 7. Convert type parameters

- **Feature:** [Convert type parameters](../../user/features/convert-type-parameters.md)
- **Code modules:** [Typing recipes](../../developer/modules/typing-recipes.md)
- **Test file(s):**
    - `test/recipes/test_convert_type_parameters.py`
    - `test/recipes/test_typing_recipe_properties.py`
- **Code file(s):** `src/renaissance/recipes/convert_type_parameters.py`, `src/renaissance/recipes/type_variable_declarations.py`,
  `src/renaissance/recipes/type_parameter_rules.py`, `src/renaissance/recipes/outcome.py`,
  `src/renaissance/integrations/python/ast/cst_names.py`

## 8. Typing modernisation

- **Feature:** [Typing modernisation](../../user/features/typing-modernisation.md)
- **Code modules:** [Typing recipes](../../developer/modules/typing-recipes.md)
- **Test file(s):**
    - `test/rejuvenation/test_migration_type_recipes.py`
    - `test/utils/test_ruff_utils.py`
    - `test/project/test_python_project.py`
- **Code file(s):** `src/rejuvenation/migration_type_recipes.py`, `src/rejuvenation/migration_report.py`,
  `src/renaissance/utils/ruff_utils.py`, `src/renaissance/project/python_project.py`
