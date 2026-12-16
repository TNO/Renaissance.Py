# Copyright (C) 2024-2026 TNO
#
# Licensed under the terms specified in the LICENSE file in the root directory
# of this repository, also available at:
# https://github.com/TNO/Renaissance.Py/blob/main/LICENSE

"""Tests for ConvertTypeParameters."""

import ast
import textwrap
from typing import cast
lazy from collections.abc import Callable

import libcst as cst
import pytest
from hamcrest import assert_that, contains_string, equal_to, has_entry, not_

from renaissance.recipes.convert_type_parameters import MIN_SUPPORTED_PYTHON, ConvertTypeParameters
from renaissance.recipes.outcome import Outcome
from renaissance.recipes.type_parameter_declarations import find_type_param_declarations
from renaissance.recipes.type_parameter_rules import PEP_696_MINIMUM, UnsafeReason
from test.recipes.outcomes_by_name import reasons, statuses


def _type_param_name(param: ast.type_param) -> str:
    """Return a parsed PEP 695 type parameter's name."""
    return cast("ast.TypeVar | ast.ParamSpec | ast.TypeVarTuple", param).name


class TestConvertTypeParameters:
    """See module docstring."""

    @pytest.mark.parametrize(
        ("functions", "expected_signatures"),
        [
            pytest.param(
                "def a(x: T) -> T:\n    return x\ndef b(y: T) -> T:\n    return y\n",
                ["def a[T](x: T) -> T:", "def b[T](y: T) -> T:"],
                id="functions",
            ),
            pytest.param(
                "class Foo:\n    def a(self, x: T) -> T:\n        return x\n    def b(self, y: T) -> T:\n        return y\n",
                ["def a[T](self, x: T) -> T:", "def b[T](self, y: T) -> T:"],
                id="methods",
            ),
        ],
    )
    def test_converts_typevar_shared_by_two_functions(
        self, create_convert: Callable[[str], ConvertTypeParameters], functions: str, expected_signatures: list[str]
    ) -> None:
        """Verify a TypeVar shared by two functions, or two methods of one class, gives each its own [T]."""
        subject = create_convert(f'from typing import TypeVar\n\n{functions}\nT = TypeVar("T")\n')
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({"T": "fixed"}))
        output = subject.apply_to_string()
        for signature in expected_signatures:
            assert_that(output, contains_string(signature))

    @pytest.mark.parametrize(
        ("functions", "converted", "untouched"),
        [
            pytest.param(
                "def a[T](x: T) -> T:\n    return x\ndef b(y: T) -> T:\n    return y\n",
                "def b[T](y: T) -> T:",
                "def a[T](x: T) -> T:",
                id="function",
            ),
            pytest.param(
                "class Foo:\n    def a[T](self, x: T) -> T:\n        return x\n    def b(self, y: T) -> T:\n        return y\n",
                "def b[T](self, y: T) -> T:",
                "def a[T](self, x: T) -> T:",
                id="method",
            ),
        ],
    )
    def test_leaves_function_with_its_own_type_parameter_alone(
        self, create_convert: Callable[[str], ConvertTypeParameters], functions: str, converted: str, untouched: str
    ) -> None:
        """Verify a function that already declares its own [T] is not rewritten, while another one using the module T is."""
        subject = create_convert(f'from typing import TypeVar\n\n{functions}\nT = TypeVar("T")\n')
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({"T": "fixed"}))
        output = subject.apply_to_string()
        assert_that(output, contains_string(converted))
        assert_that(output.count(untouched), equal_to(1))

    @pytest.mark.parametrize(
        "docstring",
        [
            pytest.param('"""One liner."""', id="single-line"),
            pytest.param('"""First line.\n\nSecond line already indented.\nThird line too.\n"""', id="multi-line"),
            pytest.param('"""Produce a cast.\n\n.. seealso::\n\n    :ref:`tutorial_casts`\n"""', id="nested-block"),
        ],
    )
    def test_converts_method_keeping_its_docstring(self, create_convert: Callable[[str], ConvertTypeParameters], docstring: str) -> None:
        """Verify converting a method's signature keeps its docstring exactly, including any nested indentation."""
        body = textwrap.indent(f"{docstring}\nreturn x\n", " " * 8)
        subject = create_convert(
            "from typing import TypeVar\n\nclass Foo:\n"
            f"    def cast(self, x: T) -> T:\n{body}"
            "    def other(self, y: T) -> T:\n        return y\n\n"
            'T = TypeVar("T")\n'
        )
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("T", "fixed"))
        assert_that(subject.apply_to_string(), contains_string(f"    def cast[T](self, x: T) -> T:\n{body}"))

    def test_converts_functions_using_a_typevar_whose_declaration_must_stay(
        self, create_convert: Callable[[str], ConvertTypeParameters]
    ) -> None:
        """Verify functions get [T] even when T's declaration can't be removed, and the declaration is kept."""
        subject = create_convert("""
            from typing import TypeVar

            __all__ = ["T"]

            def a(x: T) -> T:
                return x

            T = TypeVar("T")
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({"T": "fixed"}))
        output = subject.apply_to_string()
        assert_that(output, contains_string("def a[T](x: T) -> T:"))
        assert_that(output, contains_string('T = TypeVar("T")'))

    def test_converts_function_preserving_unusual_body_formatting(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """AI: Verify converting a signature never reformats or collapses its body's unusual formatting."""
        subject = create_convert("""
            from typing import TypeVar

            def b(x: T) -> T:
                return foo(
                    x,
                    extra=1,
                )

            T = TypeVar("T")
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("T", "fixed"))
        output = subject.apply_to_string()
        assert_that(output, contains_string("def b[T](x: T) -> T:"))
        assert_that(output, contains_string("return foo(\n        x,\n        extra=1,\n    )"))

    def test_does_not_add_redundant_type_param_to_nested_closure(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """AI: Verify a nested closure referencing an enclosing function's converted type param doesn't get its own copy."""
        # PEP 695 type parameters are already visible in nested scopes.
        subject = create_convert("""
            from typing import ParamSpec
            from collections.abc import Callable

            P = ParamSpec("P")

            def requires(func: Callable[P, int]) -> Callable[P, int]:
                def wrapper(*args: P.args, **kwargs: P.kwargs) -> int:
                    return func(*args, **kwargs)

                return wrapper
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("P", "fixed"))
        output = subject.apply_to_string()
        ast.parse(output)  # raises SyntaxError if the nested closure's edit corrupted the output
        assert_that(output, contains_string("def requires[**P](func: Callable[P, int]) -> Callable[P, int]:"))
        assert_that(output, contains_string("def wrapper(*args: P.args, **kwargs: P.kwargs) -> int:"))
        assert_that(output, not_(contains_string("wrapper[**P]")))

    @pytest.mark.parametrize(
        ("declarations", "functions", "expected_lines"),
        [
            pytest.param(
                'T = TypeVar("T")',
                "def handle(scope: int) -> None:\n    def wrap(func: Callable[[], T]) -> T:\n        return func()\n",
                ["def handle(scope: int) -> None:", "    def wrap[T](func: Callable[[], T]) -> T:"],
                id="only-nested-signature",
            ),
            pytest.param(
                'K = TypeVar("K")\nF = TypeVar("F")',
                'def keyword(name: "K | None" = None) -> "K | None":\n    def decorator(func: F) -> F:\n        return func\n',
                ['def keyword[K](name: "K | None" = None) -> "K | None":', "    def decorator[F](func: F) -> F:"],
                id="outer-and-nested-own-one-each",
            ),
            pytest.param(
                'T = TypeVar("T")',
                (
                    "def outer() -> None:\n"
                    "    def middle(x: T) -> T:\n"
                    "        def inner(y: T) -> T:\n"
                    "            return y\n"
                    "        return inner(x)\n"
                ),
                ["def outer() -> None:", "    def middle[T](x: T) -> T:", "        def inner(y: T) -> T:"],
                id="outermost-signature-of-three-levels",
            ),
        ],
    )
    def test_binds_typevar_to_the_outermost_function_whose_signature_uses_it(
        self, create_convert: Callable[[str], ConvertTypeParameters], declarations: str, functions: str, expected_lines: list[str]
    ) -> None:
        """Verify [T] goes on the outermost function whose own signature uses T, never on an enclosing one that doesn't."""
        subject = create_convert(f"from collections.abc import Callable\nfrom typing import TypeVar\n\n{declarations}\n\n{functions}")
        subject.run()
        result = statuses(subject.outcomes)

        names = [declaration.split(" = ", maxsplit=1)[0] for declaration in declarations.splitlines()]
        assert_that(result, equal_to(dict.fromkeys(names, "fixed")))
        output = subject.apply_to_string()
        for line in expected_lines:
            assert_that(output, contains_string(f"{line}\n"))

    @pytest.mark.parametrize(
        "body",
        [
            pytest.param("    y: list[T] = []\n", id="local-annotation"),
            pytest.param('    y = cast("T", x)\n', id="cast"),
        ],
    )
    def test_leaves_typevar_used_only_in_a_function_body_unattributed(
        self, create_convert: Callable[[str], ConvertTypeParameters], body: str
    ) -> None:
        """Verify a T that no enclosing signature uses gives no function a [T]."""
        source = f'from typing import TypeVar, cast\n\nT = TypeVar("T")\n\n\ndef f(x: int) -> None:\n{body}'
        subject = create_convert(source)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({}))
        assert_that(subject.apply_to_string(), equal_to(source))

    def test_merges_into_an_existing_type_params_bracket(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """AI: Verify converting a second TypeVar merges it into an existing PEP 695 bracket instead of adding a new one."""
        subject = create_convert("""
            from typing import TypeVar

            def f[U](x: U, y: T) -> T:
                return y

            T = TypeVar("T")
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("T", "fixed"))
        output = subject.apply_to_string()
        assert_that(output, contains_string("def f[U, T](x: U, y: T) -> T:"))

    def test_converts_a_decorated_overload(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """AI: Verify converting a decorated @overload signature accounts for its non-zero-column indentation."""
        subject = create_convert("""
            from typing import TypeVar, overload

            class Config:
                @overload
                def get(self, key: str, default: T = ...) -> T: ...
                def get(self, key: str, default: object = None) -> object:
                    return default

            T = TypeVar("T")
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("T", "fixed"))
        output = subject.apply_to_string()
        assert_that(output, contains_string("@overload"))
        assert_that(output, contains_string("def get[T](self, key: str, default: T = ...) -> T: ..."))

    def test_converts_function_using_two_new_type_params(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify a function using two declared type parameters gets both in one bracket."""
        subject = create_convert("""
            from typing import ParamSpec, TypeVar
            from collections.abc import Callable

            P = ParamSpec("P")
            T = TypeVar("T")

            def run_in_threadpool(func: Callable[P, T]) -> T:
                return func()

            def identity(x: T) -> T:
                return x
        """)
        subject.run()

        assert_that(statuses(subject.outcomes), equal_to({"P": "fixed", "T": "fixed"}))
        functions = {node.name: node for node in ast.parse(subject.apply_to_string()).body if isinstance(node, ast.FunctionDef)}
        assert_that([_type_param_name(param) for param in functions["run_in_threadpool"].type_params], equal_to(["P", "T"]))
        assert_that([_type_param_name(param) for param in functions["identity"].type_params], equal_to(["T"]))

    def test_outcomes_hold_the_kind_of_each_converted_name(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify each converted name is one changed outcome with its constructor: TypeVar, ParamSpec or TypeVarTuple."""
        subject = create_convert("""
            from collections.abc import Callable
            from typing import ParamSpec, TypeVar, TypeVarTuple
            T = TypeVar('T')
            P = ParamSpec('P')
            Ts = TypeVarTuple('Ts')

            def f(x: T, g: Callable[P, int], *args: *Ts) -> T:
                return x
        """)
        subject.run()

        assert_that(
            subject.outcomes,
            equal_to(
                [
                    Outcome("T", changed=True, kind="TypeVar"),
                    Outcome("P", changed=True, kind="ParamSpec"),
                    Outcome("Ts", changed=True, kind="TypeVarTuple"),
                ]
            ),
        )

    def test_orders_type_params_by_declaration(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify the added type parameters follow the order their declarations appear in the file."""
        names = ["A", "B", "C", "D", "E", "F"]
        declarations = "\n".join(f'{name} = TypeVar("{name}")' for name in names)
        parameters = ", ".join(f"{name.lower()}: {name}" for name in names)
        subject = create_convert(f"from typing import TypeVar\n{declarations}\ndef f({parameters}) -> None: ...\n")

        subject.run()

        assert_that(subject.apply_to_string(), contains_string(f"def f[{', '.join(names)}]({parameters}) -> None: ..."))

    def test_converts_function_preserving_multiline_string_literal(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify converting a function keeps a multi-line string literal whose continuation line is at column 0."""
        # Built line by line: textwrap.dedent in the fixture would otherwise be blocked by the column-0 line.
        source_lines = [
            "from typing import TypeVar",
            'T = TypeVar("T")',
            "def f(x: T) -> T:",
            '    text = """first',
            "second",
            '    third"""',
            "    return x",
        ]
        subject = create_convert("\n".join(source_lines) + "\n")
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("T", "fixed"))
        output = subject.apply_to_string()
        assert_that(output, contains_string("def f[T](x: T) -> T:"))
        text_assign = next(
            node for node in ast.walk(ast.parse(output)) if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "text"
        )
        assert_that(ast.literal_eval(text_assign.value), equal_to("first\nsecond\n    third"))

    @pytest.mark.parametrize(
        ("class_header", "expected_reasons"),
        [
            pytest.param("class Box(Generic[T]):", {"T": UnsafeReason.USED_IN_GENERIC_CLASS}, id="generic-base"),
            pytest.param("class Box(Protocol[T]):", {"T": UnsafeReason.USED_IN_GENERIC_CLASS}, id="protocol-base"),
            pytest.param("class Sub(Base[T]):", {"T": UnsafeReason.USED_IN_GENERIC_CLASS}, id="generic-subclass"),
            pytest.param("class Box[T]:", {}, id="pep695-class"),
        ],
    )
    def test_converts_function_but_not_methods_of_a_generic_class(
        self,
        create_convert: Callable[[str], ConvertTypeParameters],
        class_header: str,
        expected_reasons: dict[str, UnsafeReason],
    ) -> None:
        """Verify a standalone function gets [T] while the methods of a class generic over T keep using the class's T."""
        subject = create_convert(f"""
            from typing import Generic, Protocol, TypeVar
            T = TypeVar('T')

            {class_header}
                def get(self, x: T) -> T:
                    return x

            def first(items: list[T]) -> T:
                return items[0]
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({"T": "fixed"}))
        assert_that(reasons(subject.outcomes), equal_to(expected_reasons))
        output = subject.apply_to_string()
        assert_that(output, contains_string("def first[T](items: list[T]) -> T:"))
        assert_that(output, contains_string("    def get(self, x: T) -> T:"))

    def test_reports_typevar_used_only_in_a_generic_class(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify a TypeVar only a generic class uses is reported unsafe with its reason and left as it is."""
        subject = create_convert("""
            from typing import Generic, TypeVar
            T = TypeVar('T')

            class Box(Generic[T]):
                def get(self, x: T) -> T:
                    return x
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({"T": "unsafe"}))
        assert_that(reasons(subject.outcomes), equal_to({"T": UnsafeReason.USED_IN_GENERIC_CLASS}))
        assert_that(subject.apply_to_string(), contains_string("    def get(self, x: T) -> T:"))

    def test_ignores_methods_using_their_class_type_parameter(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify a T that is the class's own type parameter (`class Box[T]`) is not a use of the module-level T."""
        subject = create_convert("""
            from typing import TypeVar
            T = TypeVar('T')

            class Box[T]:
                def get(self, x: T) -> T:
                    return x
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({}))
        assert_that(reasons(subject.outcomes), equal_to({}))
        assert_that(subject.apply_to_string(), contains_string("    def get(self, x: T) -> T:"))

    @pytest.mark.parametrize(
        "class_header",
        [
            pytest.param("class Util:", id="plain-class"),
            pytest.param("class Box(Generic[U]):", id="generic-over-another-name"),
            pytest.param("class Box[U]:", id="pep695-class-over-another-name"),
        ],
    )
    def test_converts_method_of_a_class_not_generic_over_the_name(
        self, create_convert: Callable[[str], ConvertTypeParameters], class_header: str
    ) -> None:
        """Verify a method gets [T] when its class isn't generic over T."""
        subject = create_convert(f"""
            from typing import Generic, TypeVar
            T = TypeVar('T')
            U = TypeVar('U')

            {class_header}
                def get(self, x: T) -> T:
                    return x
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("T", "fixed"))
        assert_that(subject.apply_to_string(), contains_string("    def get[T](self, x: T) -> T:"))

    @pytest.mark.parametrize(
        ("functions", "expected_converted", "expected_unchanged"),
        [
            pytest.param(
                "def f(x: U) -> U:\n    return x\ndef g(x: U, y: Bad) -> Bad:\n    return y\n",
                "def f[U](x: U) -> U:",
                "def g(x: U, y: Bad) -> Bad:",
                id="functions",
            ),
            pytest.param(
                "class Util:\n    def f(self, x: U) -> U:\n        return x\n    def g(self, x: U, y: Bad) -> Bad:\n        return y\n",
                "    def f[U](self, x: U) -> U:",
                "    def g(self, x: U, y: Bad) -> Bad:",
                id="methods",
            ),
        ],
    )
    def test_converts_only_functions_free_of_unconvertible_typevars(
        self,
        create_convert: Callable[[str], ConvertTypeParameters],
        functions: str,
        expected_converted: str,
        expected_unchanged: str,
    ) -> None:
        """Verify a function that also uses an unconvertible TypeVar is left whole, while the others using U get [U]."""
        subject = create_convert(f'from typing import TypeVar\n\nBad = TypeVar("Bad", default=int)\nU = TypeVar("U")\n\n{functions}')
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({"Bad": "unsafe", "U": "fixed"}))
        output = subject.apply_to_string()
        assert_that(output, contains_string(expected_converted))
        assert_that(output, contains_string(expected_unchanged))

    @pytest.mark.parametrize(
        "class_declaration",
        [
            pytest.param('T = TypeVar("T")', id="plain"),
            pytest.param('T = TypeVar("T", covariant=True)', id="covariant"),
        ],
    )
    def test_converts_method_mixing_with_its_class_type_parameter(
        self, create_convert: Callable[[str], ConvertTypeParameters], class_declaration: str
    ) -> None:
        """Verify a method of a class generic over T gets [U] while keeping the class's legacy T."""
        subject = create_convert(
            f'from typing import Generic, TypeVar\n\n{class_declaration}\nU = TypeVar("U")\n\n'
            "class Box(Generic[T]):\n    def pair(self, x: T, y: U) -> tuple[T, U]:\n        return x, y\n"
        )
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry("U", "fixed"))
        assert_that(subject.apply_to_string(), contains_string("    def pair[U](self, x: T, y: U) -> tuple[T, U]:"))

    def test_converts_function_when_typevar_is_also_used_outside_functions(
        self, create_convert: Callable[[str], ConvertTypeParameters]
    ) -> None:
        """Verify a function using T is converted even though a module-level alias also uses T."""
        subject = create_convert("""
            from typing import TypeVar
            T = TypeVar('T')

            Pair = tuple[T, T]

            def first(pair: Pair) -> T:
                return pair[0]

            def same(x: T) -> T:
                return x
        """)
        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to({"T": "fixed"}))
        assert_that(subject.apply_to_string(), contains_string("def same[T](x: T) -> T:"))


_HEADER = "from collections.abc import Callable\nfrom typing import ParamSpec, TypeVar, TypeVarTuple, Unpack\n\n"
_TYPEVAR_USE = "def a(x: T) -> T:"
_PARAMSPEC_USE = "def a(f: Callable[P, int]) -> Callable[P, int]:"
_TYPEVARTUPLE_USE = "def a(*args: *Ts) -> tuple[*Ts]:"


def _source(declarations: str, signature: str) -> str:
    """Build a module with the given legacy declarations and a single function using them."""
    return f"{_HEADER}{declarations}\n\n\n{signature}\n    ...\n"


class TestConvertTypeParametersArguments:
    """Every constructor argument that PEP 695 syntax can write is carried over; the others are dropped."""

    @pytest.mark.parametrize(
        ("declaration", "signature", "expected_signature"),
        [
            pytest.param('T = TypeVar("T")', _TYPEVAR_USE, "def a[T](x: T) -> T:", id="typevar-plain"),
            pytest.param('T = TypeVar("T", int, str)', _TYPEVAR_USE, "def a[T: (int, str)](x: T) -> T:", id="typevar-constraints"),
            pytest.param('T = TypeVar("T", bound=int)', _TYPEVAR_USE, "def a[T: int](x: T) -> T:", id="typevar-bound"),
            pytest.param('T = TypeVar("T", default=int)', _TYPEVAR_USE, "def a[T = int](x: T) -> T:", id="typevar-default"),
            pytest.param(
                'T = TypeVar("T", bound=str, default=str)',
                _TYPEVAR_USE,
                "def a[T: str = str](x: T) -> T:",
                id="typevar-bound-default",
            ),
            pytest.param(
                'T = TypeVar("T", int, str, default=int)',
                _TYPEVAR_USE,
                "def a[T: (int, str) = int](x: T) -> T:",
                id="typevar-constraints-default",
            ),
            pytest.param('T = TypeVar("T", infer_variance=True)', _TYPEVAR_USE, "def a[T](x: T) -> T:", id="typevar-infer-variance"),
            pytest.param('T = TypeVar("T", covariant=True)', _TYPEVAR_USE, "def a[T](x: T) -> T:", id="typevar-covariant"),
            pytest.param('T = TypeVar("T", contravariant=True)', _TYPEVAR_USE, "def a[T](x: T) -> T:", id="typevar-contravariant"),
            pytest.param(
                'T = TypeVar("T", bound=int, covariant=True)',
                _TYPEVAR_USE,
                "def a[T: int](x: T) -> T:",
                id="typevar-bound-covariant",
            ),
            pytest.param(
                'P = ParamSpec("P", covariant=True)',
                _PARAMSPEC_USE,
                "def a[**P](f: Callable[P, int]) -> Callable[P, int]:",
                id="paramspec-covariant",
            ),
            pytest.param(
                'P = ParamSpec("P", bound=int)',
                _PARAMSPEC_USE,
                "def a[**P](f: Callable[P, int]) -> Callable[P, int]:",
                id="paramspec-bound",
            ),
            pytest.param(
                'P = ParamSpec("P")',
                _PARAMSPEC_USE,
                "def a[**P](f: Callable[P, int]) -> Callable[P, int]:",
                id="paramspec-plain",
            ),
            pytest.param(
                'P = ParamSpec("P", default=[int, str])',
                _PARAMSPEC_USE,
                "def a[**P = [int, str]](f: Callable[P, int]) -> Callable[P, int]:",
                id="paramspec-default",
            ),
            pytest.param('Ts = TypeVarTuple("Ts")', _TYPEVARTUPLE_USE, "def a[*Ts](*args: *Ts) -> tuple[*Ts]:", id="typevartuple-plain"),
            pytest.param(
                'Ts = TypeVarTuple("Ts", default=Unpack[tuple[int]])',
                _TYPEVARTUPLE_USE,
                "def a[*Ts = Unpack[tuple[int]]](*args: *Ts) -> tuple[*Ts]:",
                id="typevartuple-default",
            ),
            pytest.param(
                'Ts = TypeVarTuple("Ts", bound=int)',
                _TYPEVARTUPLE_USE,
                "def a[*Ts](*args: *Ts) -> tuple[*Ts]:",
                id="typevartuple-bound",
            ),
            pytest.param(
                'Ts = TypeVarTuple("Ts", covariant=True)',
                _TYPEVARTUPLE_USE,
                "def a[*Ts](*args: *Ts) -> tuple[*Ts]:",
                id="typevartuple-covariant",
            ),
            pytest.param('T = TypeVar("T", future_kw=1)', _TYPEVAR_USE, "def a[T](x: T) -> T:", id="unknown-keyword"),
            pytest.param('T = TypeVar("T", **options)', _TYPEVAR_USE, "def a[T](x: T) -> T:", id="double-star-keywords"),
        ],
    )
    def test_converts_keeping_every_expressible_argument(
        self,
        create_convert: Callable[[str], ConvertTypeParameters],
        declaration: str,
        signature: str,
        expected_signature: str,
    ) -> None:
        """Verify bounds and constraints of a TypeVar and defaults are carried over, and every other argument is dropped."""
        name = declaration.split(" = ", maxsplit=1)[0]
        subject = create_convert(_source(declaration, signature))
        subject.min_python = PEP_696_MINIMUM

        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry(name, "fixed"))
        output = subject.apply_to_string()
        ast.parse(output)
        assert_that(output, contains_string(expected_signature))

    @pytest.mark.parametrize(
        ("declaration", "signature", "min_python", "expected_reason"),
        [
            pytest.param(
                'T = TypeVar("T", default=int)',
                _TYPEVAR_USE,
                MIN_SUPPORTED_PYTHON,
                UnsafeReason.PEP696_VERSION_GATE,
                id="typevar-default-3.12",
            ),
            pytest.param(
                'P = ParamSpec("P", default=[int, str])',
                _PARAMSPEC_USE,
                MIN_SUPPORTED_PYTHON,
                UnsafeReason.PEP696_VERSION_GATE,
                id="paramspec-default-3.12",
            ),
            pytest.param(
                'Ts = TypeVarTuple("Ts", default=Unpack[tuple[int]])',
                _TYPEVARTUPLE_USE,
                MIN_SUPPORTED_PYTHON,
                UnsafeReason.PEP696_VERSION_GATE,
                id="typevartuple-default-3.12",
            ),
        ],
    )
    def test_refuses_argument_it_cannot_carry_over(
        self,
        create_convert: Callable[[str], ConvertTypeParameters],
        declaration: str,
        signature: str,
        min_python: tuple[int, int],
        expected_reason: UnsafeReason,
    ) -> None:
        """Verify an argument the target Python can't run is reported unsafe with its reason and the file is left unchanged."""
        name = declaration.split(" = ", maxsplit=1)[0]
        source = _source(declaration, signature)
        subject = create_convert(source)
        subject.min_python = min_python

        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, has_entry(name, "unsafe"))
        assert_that(reasons(subject.outcomes), has_entry(name, expected_reason))
        assert_that(subject.apply_to_string(), equal_to(source))

    @pytest.mark.parametrize(
        ("declarations", "signature", "min_python", "expected_reasons"),
        [
            pytest.param(
                'D = TypeVar("D", default=int)\nTs = TypeVarTuple("Ts")',
                "def a(func: Callable[[*Ts], D], *args: *Ts) -> D:",
                MIN_SUPPORTED_PYTHON,
                {"D": UnsafeReason.PEP696_VERSION_GATE, "Ts": UnsafeReason.SHARES_FUNCTION_WITH_UNCONVERTIBLE},
                id="version-gated-typevar-with-typevartuple",
            ),
            pytest.param(
                'T = TypeVar("T")\nD = TypeVar("D", default=int)',
                "def a(x: T, y: D) -> T | D:",
                MIN_SUPPORTED_PYTHON,
                {"D": UnsafeReason.PEP696_VERSION_GATE, "T": UnsafeReason.SHARES_FUNCTION_WITH_UNCONVERTIBLE},
                id="version-gated-default-declared-last",
            ),
            pytest.param(
                'P = ParamSpec("P", default=[int])\nT = TypeVar("T")',
                "def a(f: Callable[P, T]) -> Callable[P, T]:",
                MIN_SUPPORTED_PYTHON,
                {"P": UnsafeReason.PEP696_VERSION_GATE, "T": UnsafeReason.SHARES_FUNCTION_WITH_UNCONVERTIBLE},
                id="version-gated-paramspec-with-typevar",
            ),
        ],
    )
    def test_leaves_function_using_an_unconvertible_typevar_unchanged(
        self,
        create_convert: Callable[[str], ConvertTypeParameters],
        declarations: str,
        signature: str,
        min_python: tuple[int, int],
        expected_reasons: dict[str, UnsafeReason],
    ) -> None:
        """Verify a function using one unconvertible TypeVar gets none of its TypeVars converted, so it never mixes syntaxes."""
        source = _source(declarations, signature)
        subject = create_convert(source)
        subject.min_python = min_python

        subject.run()
        result = statuses(subject.outcomes)

        assert_that(result, equal_to(dict.fromkeys(expected_reasons, "unsafe")))
        assert_that(reasons(subject.outcomes), equal_to(expected_reasons))
        assert_that(subject.apply_to_string(), equal_to(source))

    @pytest.mark.parametrize(
        ("declarations", "signature", "expected_signature"),
        [
            pytest.param(
                'T = TypeVar("T", default=int)\nU = TypeVar("U")',
                "def f(x: T, y: U) -> T:",
                "def f[U, T = int](x: T, y: U) -> T:",
                id="defaulted-declared-first",
            ),
            pytest.param(
                'U = TypeVar("U")',
                "def f[T = int](x: T, y: U) -> T:",
                "def f[U, T = int](x: T, y: U) -> T:",
                id="existing-defaulted-param",
            ),
            pytest.param(
                'T = TypeVar("T", default=int)\nTs = TypeVarTuple("Ts")',
                "def f(x: T, *args: *Ts) -> T:",
                "def f[*Ts, T = int](x: T, *args: *Ts) -> T:",
                id="typevartuple-after-defaulted",
            ),
        ],
    )
    def test_places_defaulted_type_params_last(
        self,
        create_convert: Callable[[str], ConvertTypeParameters],
        declarations: str,
        signature: str,
        expected_signature: str,
    ) -> None:
        """Verify type parameters with a default come after those without one, which Python requires."""
        subject = create_convert(_source(declarations, signature))
        subject.min_python = PEP_696_MINIMUM

        subject.run()

        output = subject.apply_to_string()
        ast.parse(output)
        assert_that(output, contains_string(expected_signature))


def _imported_declarations(origin_source: str) -> dict[str, tuple[cst.Module, cst.Assign]]:
    """Return the type parameter declarations of origin_source, each with its module, as the CLI passes them."""
    module = cst.parse_module(origin_source)
    return {name: (module, declaration) for name, declaration in find_type_param_declarations(module).items()}


_SHAPES_SOURCE = 'from typing import TypeVar\n\nfrom geometry import Shape\n\nT = TypeVar("T", bound=int)\nU = TypeVar("U", bound=Shape)\n'


class TestConvertImportedTypeParameters:
    """ConvertTypeParameters with declarations imported from another project file."""

    def test_converts_a_function_from_the_imported_declaration(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify a function using an imported type parameter gets its own, with the bound of the origin's declaration."""
        subject = create_convert("from shapes import T\n\ndef f(x: T) -> T:\n    return x\n")
        subject.imported_declarations = _imported_declarations(_SHAPES_SOURCE)

        subject.run()

        assert_that(statuses(subject.outcomes), equal_to({"T": "fixed"}))
        assert_that(subject.apply_to_string(), contains_string("def f[T: int](x: T) -> T:"))

    def test_decides_each_name_of_one_import_apart(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify `from shapes import T, U` converts the uses of T while U, whose bound Shape is missing, is refused."""
        subject = create_convert("from shapes import T, U\n\ndef f(x: T) -> T:\n    return x\ndef g(x: U) -> U:\n    return x\n")
        subject.imported_declarations = _imported_declarations(_SHAPES_SOURCE)

        subject.run()

        assert_that(statuses(subject.outcomes), equal_to({"T": "fixed", "U": "unsafe"}))
        assert_that(reasons(subject.outcomes), equal_to({"U": UnsafeReason.TYPE_NAME_NOT_IN_IMPORTER}))
        output = subject.apply_to_string()
        assert_that(output, contains_string("def f[T: int](x: T) -> T:"))
        assert_that(output, contains_string("def g(x: U) -> U:"))

    def test_refuses_a_name_another_file_imports_from_this_one(self, create_convert: Callable[[str], ConvertTypeParameters]) -> None:
        """Verify an imported type parameter that another file imports again from this one is left as it is."""
        subject = create_convert("from shapes import T\n\ndef f(x: T) -> T:\n    return x\n")
        subject.imported_declarations = _imported_declarations(_SHAPES_SOURCE)
        subject.project_wide_imported_names = frozenset({"T"})

        subject.run()

        assert_that(reasons(subject.outcomes), equal_to({"T": UnsafeReason.IMPORTED_ELSEWHERE_IN_PROJECT}))
