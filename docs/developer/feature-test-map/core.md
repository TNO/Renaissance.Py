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
    - `test/syntax_tree/test_match_tree.py`
    - `test/syntax_tree/test_match_dict.py`
    - `test/syntax_tree/test_pattern_match.py`
    - `test/syntax_tree/test_pattern_kind.py`
    - `test/python/ast/test_python_matcher.py`
    - `test/python/ast/test_python_pattern_absent_parts.py`
    - `test/python/ast/test_python_pattern_definition_names.py`
    - `test/python/ast/test_python_pattern_factory.py`
    - `test/python/ast/test_python_pattern_imports.py`
    - `test/python/ast/test_python_pattern_parameters.py`
    - `test/python/ast/test_python_pattern_type_parameters.py`
    - `test/python/ast/test_python_pattern_keywords.py`
    - `test/python/ast/test_python_pattern_contained.py`
    - `test/c_cpp/test_c_match_finder.py`
- **Code file(s):** `src/renaissance/syntax_tree/match_finder.py`, `src/renaissance/syntax_tree/pattern_kind.py`,
  `src/renaissance/integrations/python/ast/factory.py`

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
- **Code files:** `src/renaissance/common/rewriter.py`, `src/renaissance/syntax_tree/ast_rewriter.py`,
  `src/renaissance/utils/ast_utils.py`

## 3. PEP 695 type parameters

- **Feature:** [PEP 695 type parameters](../../user/features/pep-695-type-parameters.md)
- **Concepts:** [Rewrite semantics](../../user/concepts/rewrite-semantics.md)
- **Code modules:** [Refactoring recipes](../../developer/modules/recipes.md)
- **Test file(s):**
    - `test/recipes/test_type_parameter_check.py`
    - `test/recipes/test_localize_type_parameters.py`
    - `test/recipes/test_convert_type_parameters.py`
    - `test/recipes/test_convert_type_parameters_variance.py`
    - `test/recipes/test_remove_orphaned_type_parameters.py`
    - `test/recipes/test_type_parameter_recipe_properties.py`
    - `test/recipes/test_type_parameter_declarations.py`
    - `test/recipes/test_type_parameter_localization.py`
    - `test/recipes/test_type_parameter_rules.py`
    - `test/recipes/test_python_refactoring.py`
    - `test/utils/test_cst_utils.py`
    - `test/utils/test_import_resolution.py`
    - `test/rejuvenation/test_migration_type_recipes.py`
- **Code file(s):** `src/renaissance/recipes/type_parameter_check.py`,
  `src/renaissance/recipes/localize_type_parameters.py`, `src/renaissance/recipes/convert_type_parameters.py`,
  `src/renaissance/recipes/remove_orphaned_type_parameters.py`, `src/renaissance/recipes/type_parameter_rules.py`,
  `src/renaissance/recipes/type_parameter_declarations.py`, `src/renaissance/recipes/type_parameter_localization.py`,
  `src/renaissance/recipes/type_parameter_uses.py`,
  `src/renaissance/recipes/python_refactoring.py`, `src/renaissance/recipes/outcome.py`,
  `src/renaissance/utils/import_resolution.py`, `src/renaissance/utils/cst_utils.py`,
  `src/rejuvenation/migration_type_recipes.py`

## 4. TYPE_CHECKING to lazy imports

- **Feature:** [TYPE_CHECKING to lazy imports](../../user/features/type-checking-to-lazy-imports.md)
- **Code modules:** [Refactoring recipes](../../developer/modules/recipes.md)
- **Test file(s):**
    - `test/recipes/test_type_checking_to_lazy.py`
    - `test/rejuvenation/test_migration_type_recipes.py`
- **Code file(s):** `src/renaissance/recipes/type_checking_to_lazy.py`, `src/renaissance/recipes/outcome.py`,
  `src/rejuvenation/migration_type_recipes.py`

## 5. Self type

- **Feature:** [Self type](../../user/features/self-type.md)
- **Code modules:** [Refactoring recipes](../../developer/modules/recipes.md)
- **Test file(s):**
    - `test/recipes/test_self_type.py`
    - `test/recipes/test_import_edits.py`
    - `test/python/ast/test_python_ast_util.py`
    - `test/rejuvenation/test_migration_type_recipes.py`
- **Code file(s):** `src/renaissance/recipes/self_type.py`, `src/renaissance/recipes/import_edits.py`,
  `src/renaissance/recipes/outcome.py`, `src/renaissance/integrations/python/ast/util.py`,
  `src/rejuvenation/migration_type_recipes.py`

## 6. Private type parameters

- **Feature:** [Private type parameters](../../user/features/private-type-parameters.md)
- **Code modules:** [Refactoring recipes](../../developer/modules/recipes.md)
- **Test file(s):**
    - `test/recipes/test_private_type_parameter_check.py`
    - `test/python/ast/test_python_ast_util.py`
    - `test/rejuvenation/test_migration_type_recipes.py`
- **Code file(s):** `src/renaissance/recipes/private_type_parameter_check.py`,
  `src/renaissance/recipes/type_parameter_rules.py`, `src/renaissance/recipes/outcome.py`,
  `src/renaissance/integrations/python/ast/util.py`, `src/rejuvenation/migration_type_recipes.py`

## 7. Typing modernisation

- **Feature:** [Typing modernisation](../../user/features/typing-modernisation.md)
- **Code modules:** [Refactoring recipes](../../developer/modules/recipes.md)
- **Test file(s):**
    - `test/rejuvenation/test_migration_type_recipes.py`
    - `test/utils/test_import_resolution.py`
    - `test/utils/test_ruff_utils.py`
- **Code file(s):** `src/rejuvenation/migration_type_recipes.py`, `src/renaissance/recipes/outcome.py`,
  `src/renaissance/recipes/type_parameter_rules.py`, `src/renaissance/utils/import_resolution.py`,
  `src/renaissance/utils/ruff_utils.py`
