"""Branch and loop facts, and the look-alikes that must not produce them."""

import ast
import textwrap
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.shape_records import ElseBranch
from python_facts_mcp.services.facts.control_flow import create_control_flow_detectors
from python_facts_mcp.services.facts.traversal import run_detectors

if TYPE_CHECKING:
    from python_facts_mcp.schemas.facts import Fact
    from python_facts_mcp.schemas.shape_records import ElseStatement

IF_ELSE = """
if ready:
    start()
else:
    wait()
"""
TRY_ELSE = """
try:
    connect()
except OSError:
    retry()
else:
    close()
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class KindCase:
    source: str
    expected: tuple[tuple[str, int], ...] = ()


@dataclass(slots=True, kw_only=True, frozen=True)
class ElseCase:
    source: str
    statement: ElseStatement


def collect_control_flow_facts(source: str) -> tuple[Fact, ...]:
    tree = ast.parse(textwrap.dedent(source))
    return tuple(run_detectors(tree, create_control_flow_detectors()))


class TestControlFlowDetectors:
    kind_cases = st.sampled_from((
        KindCase(source=IF_ELSE, expected=(('else_branch', 5),)),
        KindCase(source='if ready:\n    start()\nelif waiting:\n    wait()\n'),
        KindCase(
            source="""
                if ready:
                    start()
                elif waiting:
                    wait()
                else:
                    stop()
            """,
            expected=(('else_branch', 7),),
        ),
        KindCase(
            source="""
                if ready:
                    start()
                else:
                    if waiting:
                        wait()
            """,
            expected=(('else_branch', 5),),
        ),
        KindCase(
            source="""
                for item in items:
                    if item:
                        break
                else:
                    finish()
            """,
            expected=(('break_in_loop', 4), ('else_branch', 6)),
        ),
        KindCase(source=TRY_ELSE, expected=(('else_branch', 7),)),
        KindCase(source='while True:\n    poll()\n', expected=(('while_true', 1),)),
        KindCase(source='while running:\n    poll()\n'),
        KindCase(
            source="""
                def find(items):
                    for item in items:
                        if item:
                            return item
                    return None
            """,
            expected=(('return_in_loop', 5),),
        ),
        KindCase(
            source="""
                def find(items):
                    while items:
                        items.pop()
                    else:
                        return None
            """,
            expected=(('else_branch', 6),),
        ),
        KindCase(
            source="""
                for item in items:
                    def check():
                        return item
            """,
        ),
        KindCase(
            source="""
                match command:
                    case 'go':
                        go()
            """,
            expected=(('match_statement', 2),),
        ),
        KindCase(source='del cache[key]\n', expected=(('del_statement', 1),)),
    ))
    else_cases = st.sampled_from((
        ElseCase(source=IF_ELSE, statement='if'),
        ElseCase(
            source="""
                async def drain(queue):
                    async for item in queue:
                        handle(item)
                    else:
                        close()
            """,
            statement='for',
        ),
        ElseCase(source='for item in items:\n    go()\nelse:\n    stop()\n', statement='for'),
        ElseCase(source='while running:\n    poll()\nelse:\n    close()\n', statement='while'),
        ElseCase(source=TRY_ELSE, statement='try'),
        ElseCase(source=TRY_ELSE.replace('except OSError', 'except* OSError'), statement='try'),
    ))
    nested_source = """
        class Store:
            def drain(self):
                def poll():
                    while True:
                        del self.queue

                return poll
    """

    @given(case=kind_cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: KindCase) -> None:
        facts = collect_control_flow_facts(case.source)

        found = Counter((fact.detail.kind, fact.line) for fact in facts)

        assert found == Counter(case.expected)

    @given(case=else_cases)
    def test_else_branch_names_its_statement(self, *, case: ElseCase) -> None:
        facts = collect_control_flow_facts(case.source)

        [fact] = facts

        assert fact.detail == ElseBranch(statement=case.statement)

    def test_a_nested_fact_carries_the_full_enclosing_name(self) -> None:
        facts = collect_control_flow_facts(self.nested_source)

        symbols = {(fact.detail.kind, fact.symbol) for fact in facts}

        assert symbols == {
            ('while_true', 'Store.drain.poll'),
            ('del_statement', 'Store.drain.poll'),
        }
