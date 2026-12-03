# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for the example of nested pattern replacements."""

from hamcrest import assert_that, is_, is_not

from renaissance.recipes.examples.refactor_with_nested_compositions import (
    refactor_with_nested_compositions,
)


class TestRefactorWithNestedCompositions:
    """AI: Tests the nested-compositions refactor example produces the expected rewritten code."""

    def test_refactor_with_nested_compositions(self) -> None:
        """AI: Verify the nested-compositions refactor example produces the expected rewritten C source."""
        result = refactor_with_nested_compositions(["", ""])
        assert_that(result, is_not(None))
        expected_result_nested = """\
void f1(int a, int b, int c);
void f2(int a, int c);
void f(){
    const int a = 1;
    const int b = 2;
    int isAOne = a==1;
    int c = 0, d=0;

    //changed if expr to const
    if(isAOne){
        d++;
//changed if expr to const
if(isAOne){
    d++;c=d;
//changed function f1 to f2
f2(a,c);
;
}
      //changed function f1 to f2
      f2(a,c);
    ;
    }
            //changed function f1 to f2
            f2(a,c);
    if (a==2) {
        c++;

        //changed function f1 to f2
        f2(a,c);
    }

    //changed function f1 to f2
    f2(a,c);
}"""
        # TODO(pjljvandelaar): Remove this assert; the assert_that below checks the same equality.
        #  https://github.com/TNO/Renaissance.Py/issues/187
        assert result == expected_result_nested
        assert_that(result, is_(expected_result_nested))
