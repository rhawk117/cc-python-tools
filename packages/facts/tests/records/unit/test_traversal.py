"""The ancestor-aware walk and the symbol each visited node belongs to."""

import ast
import textwrap
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.shape_records import FutureAnnotations
from python_facts_mcp.services.facts.traversal import (
    ancestors_within_scope,
    enclosing_class,
    run_detectors,
    symbol_of,
    walk_with_ancestors,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain
    from python_facts_mcp.services.facts.traversal import VisitedNode

SOURCE = """
    class Store:
        size = alpha

        def save(self):
            async def load():
                beta
            return lambda: gamma


    delta
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class NameCase:
    name: str
    symbol: str | None
    scope: str


@dataclass(slots=True, kw_only=True, frozen=True)
class DefinitionCase:
    name: str
    symbol: str
    owner: str | None


@dataclass(slots=True, kw_only=True, frozen=True)
class NameDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Name):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=FutureAnnotations())


def parse_body(source: str) -> ast.Module:
    return ast.parse(textwrap.dedent(source))


def find_visit(label: str) -> VisitedNode:
    visits = walk_with_ancestors(parse_body(SOURCE))
    named = (ast.Name, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    return next(
        (node, ancestors)
        for node, ancestors in visits
        if isinstance(node, named) and getattr(node, 'id', getattr(node, 'name', None)) == label
    )


class TestWalkWithAncestors:
    sources = st.sampled_from((SOURCE, 'value = [item for item in items]', 'def run(a=1): ...'))

    @given(source=sources)
    def test_visits_every_node_once(self, *, source: str) -> None:
        tree = parse_body(source)

        visited = Counter(type(node) for node, _ in walk_with_ancestors(tree))

        assert visited == Counter(type(node) for node in ast.walk(tree))

    @given(source=sources)
    def test_each_chain_runs_from_the_root_to_the_parent(self, *, source: str) -> None:
        tree = parse_body(source)

        broken = {
            type(node).__name__
            for node, ancestors in walk_with_ancestors(tree)
            if ancestors
            and not (ancestors[0] is tree and node in ast.iter_child_nodes(ancestors[-1]))
        }

        assert broken == set()


class TestSymbols:
    names = st.sampled_from((
        NameCase(name='alpha', symbol='Store', scope='Assign'),
        NameCase(name='beta', symbol='Store.save.load', scope='Expr'),
        NameCase(name='gamma', symbol='Store.save', scope=''),
        NameCase(name='delta', symbol=None, scope='Module/Expr'),
    ))
    definitions = st.sampled_from((
        DefinitionCase(name='Store', symbol='Store', owner=None),
        DefinitionCase(name='save', symbol='Store.save', owner='Store'),
        DefinitionCase(name='load', symbol='Store.save.load', owner=None),
    ))

    @given(case=names)
    def test_a_node_belongs_to_its_full_enclosing_name(self, *, case: NameCase) -> None:
        assert symbol_of(*find_visit(case.name)) == case.symbol

    @given(case=names)
    def test_the_scope_chain_starts_below_the_nearest_scope(self, *, case: NameCase) -> None:
        _, ancestors = find_visit(case.name)

        scoped = ancestors_within_scope(ancestors)

        assert '/'.join(type(node).__name__ for node in scoped) == case.scope

    @given(case=definitions)
    def test_a_definition_is_named_by_itself(self, *, case: DefinitionCase) -> None:
        assert symbol_of(*find_visit(case.name)) == case.symbol

    @given(case=definitions)
    def test_only_a_direct_class_parent_is_the_enclosing_class(
        self, *, case: DefinitionCase
    ) -> None:
        _, ancestors = find_visit(case.name)

        owner = enclosing_class(ancestors)

        assert getattr(owner, 'name', None) == case.owner


class TestRunDetectors:
    @pytest.fixture
    def detectors(self) -> tuple[NodeDetector, ...]:
        return (NameDetector(), NameDetector())

    def test_every_detector_sees_every_node(self, detectors: tuple[NodeDetector, ...]) -> None:
        facts = run_detectors(parse_body(SOURCE), detectors)

        found = Counter((fact.line, fact.symbol) for fact in facts)

        assert found == {
            (3, 'Store'): 4,
            (7, 'Store.save.load'): 2,
            (8, 'Store.save'): 2,
            (11, None): 2,
        }
