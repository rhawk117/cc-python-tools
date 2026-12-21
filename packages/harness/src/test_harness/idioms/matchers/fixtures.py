"""Matchers over test functions and fixtures.

They cover what a @given test receives, how fixtures are scoped, which tests patch process
state directly and whether assertion helpers hide their own frames.
"""

import ast
from itertools import islice
from typing import TYPE_CHECKING

from test_harness.idioms.matchers.base import Match
from test_harness.idioms.source import FixtureDefinition
from test_harness.structs import FrozenStruct

if TYPE_CHECKING:
    from collections.abc import Iterator

    from test_harness.idioms.source import ModuleFunction, ParsedModule


def find_given(function: ModuleFunction, module: ParsedModule) -> ast.Call | None:
    return next(
        (
            decorator
            for decorator in function.node.decorator_list
            if isinstance(decorator, ast.Call)
            and module.imports.qualify(decorator.func) == 'hypothesis.given'
        ),
        None,
    )


def unbound_parameters(function: ModuleFunction, given: ast.Call) -> list[str]:
    parameters = function.parameter_names
    by_keyword = {item.arg for item in given.keywords if item.arg is not None}
    by_position = set(islice(reversed(parameters), len(given.args)))
    return [name for name in parameters if name not in by_keyword | by_position]


class GivenFixtureMatch(
    FrozenStruct, frozen=True, tag_field='matcher', tag='given-function-fixture'
):
    builtin_fixtures: frozenset[str] = frozenset()

    def describe(self) -> str:
        return '@given test taking a function-scoped fixture, built-in or project'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        for function in module.iter_functions():
            if (given := find_given(function, module)) is None:
                continue
            visible = module.visible_function_fixtures(function) | self.builtin_fixtures
            requested = [name for name in unbound_parameters(function, given) if name in visible]
            yield from (Match.at(function.node, name) for name in requested)


class GivenUsefixturesMatch(
    FrozenStruct, frozen=True, tag_field='matcher', tag='given-usefixtures'
):
    def describe(self) -> str:
        return '@given test under @pytest.mark.usefixtures, on the test or its class'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        for function in module.iter_functions():
            has_given = find_given(function, module) is not None
            if has_given and 'pytest.mark.usefixtures' in function.decorators(module.imports):
                yield Match.at(function.node)


class ScopedFixtureMethodMatch(
    FrozenStruct, frozen=True, tag_field='matcher', tag='scoped-fixture-method'
):
    scopes: frozenset[str] = frozenset({'class', 'module', 'package', 'session'})

    def describe(self) -> str:
        return f'fixture method on a class with scope {", ".join(sorted(self.scopes))}'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        methods = (function for function in module.iter_functions() if function.owner)
        for function in methods:
            fixture = FixtureDefinition.read(function, module.imports)
            if fixture is None or fixture.scope not in self.scopes:
                continue
            if 'classmethod' not in module.imports.decorator_names(function.node):
                yield Match.at(function.node, fixture.scope)


class ParameterMatch(FrozenStruct, frozen=True, tag_field='matcher', tag='test-parameter'):
    names: frozenset[str]

    def describe(self) -> str:
        return f'test function requesting {", ".join(sorted(self.names))}'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        tests = (
            function
            for function in module.iter_functions()
            if function.node.name.startswith('test')
        )
        for function in tests:
            requested = sorted(self.names.intersection(function.parameter_names))
            yield from (Match.at(function.node, name) for name in requested)


def hides_traceback(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    first = next(iter(function.body), None)
    if not isinstance(first, ast.Assign):
        return False
    targets = {target.id for target in first.targets if isinstance(target, ast.Name)}
    is_true = isinstance(first.value, ast.Constant) and first.value.value is True
    return '__tracebackhide__' in targets and is_true


class AssertHelperMatch(FrozenStruct, frozen=True, tag_field='matcher', tag='assert-helper'):
    prefix: str = 'assert_'

    def describe(self) -> str:
        return f'{self.prefix}* function not starting with __tracebackhide__ = True'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        helpers = (
            node
            for node in ast.walk(module.tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
            and node.name.startswith(self.prefix)
        )
        yield from (Match.at(node) for node in helpers if not hides_traceback(node))
