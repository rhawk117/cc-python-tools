"""Exception and asyncio facts, and the look-alikes that must not produce them."""

import ast
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_facts_mcp.schemas.module_records import ExceptionBaseHandler, TryBlock
from python_facts_mcp.services.facts.async_calls import create_async_call_detectors
from python_facts_mcp.services.facts.exceptions import create_exception_detectors
from python_facts_mcp.services.facts.traversal import run_detectors

if TYPE_CHECKING:
    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import Fact


@dataclass(slots=True, kw_only=True, frozen=True)
class KindCase:
    source: str
    expected: tuple[tuple[str, int], ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class DetailCase:
    source: str
    expected: tuple[TryBlock | ExceptionBaseHandler, ...]


def handled(clause: str) -> str:
    return f'try:\n    connect()\n{clause}\n    retry()\n'


def raised_in_handler(statement: str) -> str:
    return f'try:\n    connect()\nexcept OSError as error:\n    {statement}\n'


def find_facts(source: str, detectors: tuple[NodeDetector, ...]) -> tuple[Fact, ...]:
    return tuple(run_detectors(ast.parse(source), detectors))


def kinds_and_lines(facts: tuple[Fact, ...]) -> Counter[tuple[str, int]]:
    return Counter((fact.detail.kind, fact.line) for fact in facts)


class TestExceptionDetectors:
    shape_cases = st.sampled_from((
        KindCase(
            source=handled('except OSError:'),
            expected=(('try_block', 1),),
        ),
        KindCase(
            source=handled('except Exception:'),
            expected=(('try_block', 1), ('exception_base_handler', 3)),
        ),
        KindCase(
            source=handled('except:'),
            expected=(('try_block', 1), ('exception_base_handler', 3)),
        ),
        KindCase(
            source=handled('except (OSError, BaseException):'),
            expected=(('try_block', 1), ('exception_base_handler', 3)),
        ),
        KindCase(
            source=raised_in_handler('raise LostError(host)'),
            expected=(('try_block', 1), ('raise_without_cause', 4)),
        ),
        KindCase(
            source=raised_in_handler('raise LostError(host) from error'),
            expected=(('try_block', 1),),
        ),
        KindCase(
            source=raised_in_handler('raise'),
            expected=(('try_block', 1),),
        ),
        KindCase(
            source='def connect(host):\n    raise LostError(host)\n',
            expected=(),
        ),
        KindCase(
            source=(
                'try:\n    connect()\nexcept OSError:\n'
                '    def report():\n        raise ReportError(host)\n'
            ),
            expected=(('try_block', 1),),
        ),
    ))
    detail_cases = st.sampled_from((
        DetailCase(
            source=(
                'try:\n    connect()\n    send()\n'
                'except (OSError, ValueError):\n    retry()\n'
                'except KeyError:\n    skip()\n'
            ),
            expected=(
                TryBlock(
                    handlers=2,
                    statements_in_try=2,
                    caught=('OSError', 'ValueError', 'KeyError'),
                ),
            ),
        ),
        DetailCase(
            source='try:\n    if ready:\n        send()\nfinally:\n    close()\n',
            expected=(TryBlock(handlers=0, statements_in_try=2, caught=()),),
        ),
        DetailCase(
            source=handled('except:'),
            expected=(ExceptionBaseHandler(caught='bare'),),
        ),
        DetailCase(
            source=handled('except Exception:'),
            expected=(ExceptionBaseHandler(caught='Exception'),),
        ),
    ))

    @given(case=shape_cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: KindCase) -> None:
        facts = find_facts(case.source, create_exception_detectors())

        assert kinds_and_lines(facts) == Counter(case.expected)

    @given(case=detail_cases)
    def test_details_describe_the_handlers(self, *, case: DetailCase) -> None:
        facts = find_facts(case.source, create_exception_detectors())
        kinds = {detail.kind for detail in case.expected}
        details = Counter(fact.detail for fact in facts if fact.detail.kind in kinds)

        assert details == Counter(case.expected)


class TestAsyncCallDetectors:
    shape_cases = st.sampled_from((
        KindCase(
            source='async def run(first, second):\n    await asyncio.gather(first, second)\n',
            expected=(('asyncio_gather', 2),),
        ),
        KindCase(
            source='async def run(path):\n    return await asyncio.to_thread(read, path)\n',
            expected=(('asyncio_to_thread', 2),),
        ),
        KindCase(
            source=(
                'async def run(first):\n'
                '    async with asyncio.TaskGroup() as group:\n'
                '        group.create_task(first)\n'
            ),
            expected=(),
        ),
        KindCase(
            source='async def run(results):\n    await results.gather()\n',
            expected=(),
        ),
    ))

    @given(case=shape_cases)
    def test_each_kind_fires_on_its_shape_only(self, *, case: KindCase) -> None:
        facts = find_facts(case.source, create_async_call_detectors())

        assert kinds_and_lines(facts) == Counter(case.expected)
