"""Function shape and mutable default facts, and the symbols that locate them."""

import ast
import textwrap
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.shape_records import FunctionShape
from python_facts_mcp.services.facts.control_flow import create_control_flow_detectors
from python_facts_mcp.services.facts.functions import create_function_shape_detectors
from python_facts_mcp.services.facts.traversal import run_detectors

if TYPE_CHECKING:
    from python_facts_mcp.schemas.facts import Fact


@dataclass(slots=True, kw_only=True, frozen=True)
class KindCase:
    source: str
    expected: tuple[tuple[str, int], ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class ShapeCase:
    source: str
    symbol: str
    expected: FunctionShape


def collect_shape_facts(source: str) -> tuple[Fact, ...]:
    tree = ast.parse(textwrap.dedent(source))
    return tuple(run_detectors(tree, create_function_shape_detectors()))


class TestFunctionShapeDetectors:
    kind_cases = st.sampled_from((
        KindCase(
            source="""
                def load(path):
                    return path


                class Store:
                    def save(self, item):
                        return item
            """,
            expected=(('function_shape', 2), ('function_shape', 7)),
        ),
        KindCase(
            source='def load(paths=[]):\n    return paths\n',
            expected=(('function_shape', 1), ('mutable_default', 1)),
        ),
        KindCase(
            source='def load(*, options=dict()):\n    return options\n',
            expected=(('function_shape', 1), ('mutable_default', 1)),
        ),
        KindCase(
            source='def load(paths=(), names=frozenset(), limit=None):\n    return paths\n',
            expected=(('function_shape', 1),),
        ),
    ))
    shape_cases = st.sampled_from((
        ShapeCase(
            source="""
                class Store:
                    def save(self, item, /, *rest, flag, **extra) -> None:
                        return None
            """,
            symbol='Store.save',
            expected=FunctionShape(
                parameters=4,
                positional=1,
                statements=1,
                max_depth=0,
                is_async=False,
                returns_annotated=True,
            ),
        ),
        ShapeCase(
            source="""
                class Store:
                    @staticmethod
                    def save(item, flag):
                        return item
            """,
            symbol='Store.save',
            expected=FunctionShape(
                parameters=2,
                positional=2,
                statements=1,
                max_depth=0,
                is_async=False,
                returns_annotated=False,
            ),
        ),
        ShapeCase(
            source="""
                async def drain(queue):
                    while queue:
                        if queue.ready:
                            await queue.get()
                        elif queue.closed:
                            for item in queue:
                                item.cancel()
            """,
            symbol='drain',
            expected=FunctionShape(
                parameters=1,
                positional=1,
                statements=6,
                max_depth=3,
                is_async=True,
                returns_annotated=False,
            ),
        ),
        ShapeCase(
            source="""
                def outer():
                    def inner():
                        if ready:
                            return 1
                        return 2
                    return inner
            """,
            symbol='outer',
            expected=FunctionShape(
                parameters=0,
                positional=0,
                statements=1,
                max_depth=0,
                is_async=False,
                returns_annotated=False,
            ),
        ),
    ))
    nested_source = """
        def load():
            def parse(seen=[]):
                pass


        class Store:
            def save(self):
                pass
    """

    @given(case=kind_cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: KindCase) -> None:
        facts = collect_shape_facts(case.source)

        found = Counter((fact.detail.kind, fact.line) for fact in facts)

        assert found == Counter(case.expected)

    @given(case=shape_cases)
    def test_shape_detail_describes_the_function(self, *, case: ShapeCase) -> None:
        facts = collect_shape_facts(case.source)

        shapes = {
            fact.symbol: fact.detail for fact in facts if fact.detail.kind == 'function_shape'
        }

        assert shapes[case.symbol] == case.expected

    def test_symbols_are_qualified_by_enclosing_definitions(self) -> None:
        facts = collect_shape_facts(self.nested_source)

        symbols = {(fact.detail.kind, fact.symbol) for fact in facts}

        assert symbols == {
            ('function_shape', 'load'),
            ('function_shape', 'load.parse'),
            ('mutable_default', 'load.parse'),
            ('function_shape', 'Store.save'),
        }

    @given(case=kind_cases)
    def test_control_flow_detectors_report_no_shapes(self, *, case: KindCase) -> None:
        tree = ast.parse(textwrap.dedent(case.source))

        facts = tuple(run_detectors(tree, create_control_flow_detectors()))

        assert not facts
