"""Shared AST vocabulary: dotted names, receivers and statement and parameter counts."""

import ast
import textwrap
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.services.parsing.syntax import (
    FUNCTION_TYPES,
    ParameterCounts,
    count_parameters,
    count_statements,
    dotted_name,
    takes_receiver,
)

if TYPE_CHECKING:
    from python_facts_mcp.services.parsing.syntax import FunctionDefinition


@dataclass(slots=True, kw_only=True, frozen=True)
class DottedNameCase:
    expression: str
    expected: str | None


@dataclass(slots=True, kw_only=True, frozen=True)
class StatementCase:
    source: str
    expected: int


@dataclass(slots=True, kw_only=True, frozen=True)
class ParameterCase:
    source: str
    expected: ParameterCounts


@dataclass(slots=True, kw_only=True, frozen=True)
class ReceiverCase:
    name: str
    expected: bool


def parse_body(source: str) -> ast.Module:
    return ast.parse(textwrap.dedent(source))


def first_function(owner: ast.Module | ast.ClassDef) -> FunctionDefinition:
    return next(node for node in owner.body if isinstance(node, FUNCTION_TYPES))


def first_class_or_module(tree: ast.Module) -> ast.Module | ast.ClassDef:
    return next((node for node in tree.body if isinstance(node, ast.ClassDef)), tree)


def function_named(owner: ast.Module | ast.ClassDef, name: str) -> FunctionDefinition:
    functions = (item for item in owner.body if isinstance(item, FUNCTION_TYPES))
    return next(item for item in functions if item.name == name)


class TestDottedName:
    cases = st.sampled_from((
        DottedNameCase(expression='name', expected='name'),
        DottedNameCase(expression='os.environ', expected='os.environ'),
        DottedNameCase(expression='make().attribute', expected=None),
        DottedNameCase(expression='items[0].attribute', expected=None),
    ))

    @given(case=cases)
    def test_only_name_and_attribute_chains_have_a_dotted_name(
        self, *, case: DottedNameCase
    ) -> None:
        expression = ast.parse(case.expression, mode='eval').body

        assert dotted_name(expression) == case.expected


class TestCountStatements:
    cases = st.sampled_from((
        StatementCase(
            source="""
                def run():
                    value = 1
                    return value
            """,
            expected=2,
        ),
        StatementCase(
            source="""
                def run(items):
                    if items:
                        for item in items:
                            item.close()
                    return None
            """,
            expected=4,
        ),
        StatementCase(
            source="""
                def run():
                    def helper():
                        return 1
                    class Local:
                        size = 1
                    return helper, Local
            """,
            expected=1,
        ),
        StatementCase(
            source="""
                def run(ready):
                    if ready:
                        def helper(): ...
                    handler = lambda: 1
                    return handler
            """,
            expected=3,
        ),
    ))

    @given(case=cases)
    def test_counts_statements_of_the_own_scope(self, *, case: StatementCase) -> None:
        assert count_statements(first_function(parse_body(case.source))) == case.expected


class TestCountParameters:
    cases = st.sampled_from((
        ParameterCase(
            source="""
                class Store:
                    def save(self, item, /, *rest, flag, **extra): ...
            """,
            expected=ParameterCounts(parameters=4, positional=1),
        ),
        ParameterCase(
            source='def save(self, item, /, *rest, flag, **extra): ...',
            expected=ParameterCounts(parameters=5, positional=2),
        ),
        ParameterCase(
            source="""
                class Store:
                    @staticmethod
                    def save(self, item, /, *rest, flag, **extra): ...
            """,
            expected=ParameterCounts(parameters=5, positional=2),
        ),
        ParameterCase(
            source="""
                class Store:
                    def collect(*items, **options): ...
            """,
            expected=ParameterCounts(parameters=2, positional=0),
        ),
    ))

    @given(case=cases)
    def test_counts_every_parameter_kind_and_leaves_out_the_receiver(
        self, *, case: ParameterCase
    ) -> None:
        owner = first_class_or_module(parse_body(case.source))

        assert count_parameters(first_function(owner), owner) == case.expected


class TestTakesReceiver:
    source = """
        class Store:
            def save(self): ...

            @classmethod
            def create(cls): ...

            @staticmethod
            def build(): ...

            @functools.staticmethod
            def build_dotted(): ...


        def save(self): ...
    """
    cases = st.sampled_from((
        ReceiverCase(name='save', expected=True),
        ReceiverCase(name='create', expected=True),
        ReceiverCase(name='build', expected=False),
        ReceiverCase(name='build_dotted', expected=False),
    ))

    @pytest.fixture
    def tree(self) -> ast.Module:
        return parse_body(self.source)

    @given(case=cases)
    def test_methods_in_the_class_body_take_a_receiver_unless_static(
        self, *, case: ReceiverCase
    ) -> None:
        store = first_class_or_module(parse_body(self.source))

        assert takes_receiver(function_named(store, case.name), store) is case.expected

    def test_function_outside_a_class_body_takes_none(self, tree: ast.Module) -> None:
        assert takes_receiver(function_named(tree, 'save'), tree) is False
