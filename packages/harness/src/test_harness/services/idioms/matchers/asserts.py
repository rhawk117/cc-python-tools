"""The `assert` matcher: an assert whose test hides its failure or changes state."""

import ast
from typing import TYPE_CHECKING

from test_harness.schemas.base import FrozenStruct
from test_harness.services.idioms.matchers.base import Match

if TYPE_CHECKING:
    from collections.abc import Iterator

    from test_harness.services.idioms.source import ImportMap, ParsedModule


def iter_calls(test: ast.expr) -> Iterator[ast.Call]:
    yield from (node for node in ast.walk(test) if isinstance(node, ast.Call))


def is_ordered_collection(node: ast.expr, imports: ImportMap) -> bool:
    if isinstance(node, ast.List | ast.Tuple | ast.ListComp):
        return True
    is_call = isinstance(node, ast.Call)
    return is_call and imports.qualify(node.func) in {'sorted', 'list', 'tuple'}


def is_empty_literal(node: ast.expr) -> bool:
    return isinstance(node, ast.List | ast.Tuple) and not node.elts


def iter_equality_operands(test: ast.expr) -> Iterator[ast.expr]:
    for node in ast.walk(test):
        is_equality = isinstance(node, ast.Compare) and all(
            isinstance(operator, ast.Eq | ast.NotEq) for operator in node.ops
        )
        if is_equality:
            operands = (node.left, *node.comparators)
            if not any(map(is_empty_literal, operands)):
                yield from operands


def compares_ordered_collections(test: ast.expr, imports: ImportMap) -> bool:
    return any(is_ordered_collection(operand, imports) for operand in iter_equality_operands(test))


class AssertMatch(FrozenStruct, frozen=True, tag_field='matcher', tag='assert'):
    calls: frozenset[str] = frozenset()
    methods: frozenset[str] = frozenset()
    ordered_comparison: bool = False

    def describe(self) -> str:
        return '; '.join(self.iter_facts())

    def iter_facts(self) -> Iterator[str]:
        if self.calls:
            yield f'assert calling {", ".join(sorted(self.calls))}'
        if self.methods:
            yield f'assert calling methods {", ".join(sorted(self.methods))}'
        if self.ordered_comparison:
            yield 'assert comparing an ordered collection with == or !='

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        asserts = (node for node in ast.walk(module.tree) if isinstance(node, ast.Assert))
        yield from (Match.at(node) for node in asserts if self.flags(node.test, module.imports))

    def flags(self, test: ast.expr, imports: ImportMap) -> bool:
        return any((
            self.calls_named_function(test, imports),
            self.calls_named_method(test),
            self.ordered_comparison and compares_ordered_collections(test, imports),
        ))

    def calls_named_function(self, test: ast.expr, imports: ImportMap) -> bool:
        return any(imports.qualify(call.func) in self.calls for call in iter_calls(test))

    def calls_named_method(self, test: ast.expr) -> bool:
        return any(
            isinstance(call.func, ast.Attribute) and call.func.attr in self.methods
            for call in iter_calls(test)
        )
