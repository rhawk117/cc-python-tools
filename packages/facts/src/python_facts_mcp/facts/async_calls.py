"""Calls to asyncio.gather and asyncio.to_thread, matched on the dotted callee."""

import ast
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from python_facts_mcp.facts.module_records import AsyncioGather, AsyncioToThread
from python_facts_mcp.facts.report import Fact
from python_facts_mcp.facts.traversal import symbol_of
from python_facts_mcp.parsing.syntax import dotted_name

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.facts.report import AncestorChain, NodeDetector

type AsyncioCall = AsyncioGather | AsyncioToThread


def default_asyncio_calls() -> dict[str, AsyncioCall]:
    return {'asyncio.gather': AsyncioGather(), 'asyncio.to_thread': AsyncioToThread()}


@dataclass(slots=True, kw_only=True, frozen=True)
class AsyncioCallDetector:
    calls: dict[str, AsyncioCall] = field(default_factory=default_asyncio_calls)

    def detail_of(self, call: ast.Call) -> AsyncioCall | None:
        callee = dotted_name(call.func)
        return None if callee is None else self.calls.get(callee)

    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ast.Call):
            return
        detail = self.detail_of(node)
        if detail is not None:
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=detail)


def create_async_call_detectors() -> tuple[NodeDetector, ...]:
    return (AsyncioCallDetector(),)
