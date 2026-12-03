# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""AI: Example script demonstrating replacement of if-else statements with ternary operators in C source."""

# This script demonstrates the use of the Renaissance.Py library to parse and rewrite C code.
# It specifically showcases the replacement of if-else statements with ternary operators.
from renaissance.core.match import find_all
from renaissance.core.model import ASTFactory
from renaissance.core.rewrite import ASTRewriter
from renaissance.parser_bindings.clang.libclang import ClangASTNode, CPatternFactory

example_code = """
        int a = 1;
        int b = 2;
        int c = 3;
        int d = 4;
        void f(){
            if (a==1) {
                c++;
                b = 2;
                d++;
            }
            else {
                c++;
                b = 3;
                d++;
            }
        }
        """


def replace_if_with_ternary():
    """Replace if-else statements in the given C code with ternary operator expressions.

    This function performs the following steps:
    1. Creates an AST factory with the specified arguments.
    2. Creates a pattern factory using the AST factory.
    3. Defines a pattern for if-else statements.
    4. Creates a translation unit from the provided example code.
    5. Initializes an AST rewriter for the translation unit.
    6. Searches for matches of the if-else pattern in the translation unit.
    7. Replaces matched if-else statements with ternary operator expressions.
    8. Returns the rewritten code as a string.

    Returns:
        str: The rewritten C code with if-else statements replaced by ternary operators.

    """
    # Create a factory with arguments from the command line, for example, -I/usr/include
    factory = ASTFactory(ClangASTNode, [])
    # Create a pattern factory (using the factory (hence also its args)
    pattern_factory = CPatternFactory(factory)
    if_else_patterns = pattern_factory.create_statements("if($exp){$$before;b=$d1;$$after;}else{$$before;b=$d2;$$after;}")
    # TODO(pjljvandelaar): Should b be $b? Or is the pattern intentionally limited to this fixed variable name?
    #  https://github.com/TNO/Renaissance.Py/issues/187

    # Create translation unit
    atu = factory.create_from_text(example_code, "test.c")
    # Create an ASTRewriter
    rewriter = ASTRewriter(atu)
    # Search matches and replace them
    for match in find_all(atu.children, if_else_patterns):
        # TODO(pjljvandelaar): Should a filter function be applied to ensure correctness?
        #  Currently the replacement is not correct when e.g., b is used in $$before
        #  and when $$before changes the value of $exp.
        #  https://github.com/TNO/Renaissance.Py/issues/187
        rewriter.replace("$$before; b=($exp) ? $d1:$d2; $$after;", match)
    # Return the rewritten code
    return rewriter.apply_to_string().strip()


if __name__ == "__main__":
    result = replace_if_with_ternary()
    print(result)
