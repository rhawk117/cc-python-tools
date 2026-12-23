"""Try blocks, handlers of the exception base classes, and raises without a cause."""

import ast
from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.module_records import (
    ExceptionBaseHandler,
    RaiseWithoutCause,
    TryBlock,
)
from python_facts_mcp.services.facts.traversal import ancestors_within_scope, symbol_of
from python_facts_mcp.services.parsing.syntax import count_block_statements

if TYPE_CHECKING:
    from collections.abc import Iterator
    from typing import TypeIs

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain
    from python_facts_mcp.schemas.module_records import ExceptionBaseName

type TryStatement = ast.Try | ast.TryStar

BARE_HANDLER = 'bare'
EXCEPTION_BASE_NAMES = frozenset({'Exception', 'BaseException', BARE_HANDLER})


def caught_names(handler: ast.ExceptHandler) -> tuple[str, ...]:
    caught = handler.type
    if caught is None:
        return (BARE_HANDLER,)
    if isinstance(caught, ast.Tuple):
        return tuple(ast.unparse(item) for item in caught.elts)
    return (ast.unparse(caught),)


def is_exception_base(name: str) -> TypeIs[ExceptionBaseName]:
    return name in EXCEPTION_BASE_NAMES


def describe_try_block(statement: TryStatement) -> TryBlock:
    caught = chain.from_iterable(caught_names(item) for item in statement.handlers)
    return TryBlock(
        handlers=len(statement.handlers),
        statements_in_try=count_block_statements(statement.body),
        caught=tuple(caught),
    )


def raises_new_exception_without_cause(statement: ast.Raise) -> bool:
    return isinstance(statement.exc, ast.Call) and statement.cause is None


def is_inside_except_handler(ancestors: AncestorChain) -> bool:
    lineage = ancestors_within_scope(ancestors)
    return any(isinstance(node, ast.ExceptHandler) for node in lineage)


@dataclass(slots=True, kw_only=True, frozen=True)
class TryBlockDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, (ast.Try, ast.TryStar)):
            yield Fact(
                line=node.lineno,
                symbol=symbol_of(node, ancestors),
                detail=describe_try_block(node),
            )


@dataclass(slots=True, kw_only=True, frozen=True)
class ExceptionBaseHandlerDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ast.ExceptHandler):
            return
        symbol = symbol_of(node, ancestors)
        for name in caught_names(node):
            if is_exception_base(name):
                yield Fact(
                    line=node.lineno,
                    symbol=symbol,
                    detail=ExceptionBaseHandler(caught=name),
                )


@dataclass(slots=True, kw_only=True, frozen=True)
class RaiseWithoutCauseDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ast.Raise) or not raises_new_exception_without_cause(node):
            return
        if is_inside_except_handler(ancestors):
            yield Fact(
                line=node.lineno,
                symbol=symbol_of(node, ancestors),
                detail=RaiseWithoutCause(),
            )


def create_exception_detectors() -> tuple[NodeDetector, ...]:
    return (TryBlockDetector(), ExceptionBaseHandlerDetector(), RaiseWithoutCauseDetector())
