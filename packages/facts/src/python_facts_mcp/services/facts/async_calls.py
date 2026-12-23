"""Calls to asyncio.gather and asyncio.to_thread, matched on the dotted callee."""

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.module_records import AsyncioGather, AsyncioToThread
from python_facts_mcp.services.facts.traversal import symbol_of
from python_facts_mcp.services.parsing.syntax import dotted_name

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain

type AsyncioCall = AsyncioGather | AsyncioToThread


@dataclass(slots=True, kw_only=True, frozen=True)
class AsyncioCallDetector:
    callee: str
    detail: AsyncioCall

    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ast.Call):
            return
        if dotted_name(node.func) != self.callee:
            return
        yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=self.detail)


def create_async_call_detectors() -> tuple[NodeDetector, ...]:
    return (
        AsyncioCallDetector(callee='asyncio.gather', detail=AsyncioGather()),
        AsyncioCallDetector(callee='asyncio.to_thread', detail=AsyncioToThread()),
    )
