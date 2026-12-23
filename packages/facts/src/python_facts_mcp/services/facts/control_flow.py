"""Branch and loop shapes: else branches, infinite loops, loop exits, match and del."""

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.shape_records import (
    BreakInLoop,
    DelStatement,
    ElseBranch,
    MatchStatement,
    ReturnInLoop,
    WhileTrue,
)
from python_facts_mcp.services.facts.shapes import elif_branch, is_within_loop_body
from python_facts_mcp.services.facts.traversal import symbol_of

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain
    from python_facts_mcp.schemas.shape_records import ElseStatement

type ElseOwner = ast.If | ast.For | ast.AsyncFor | ast.While | ast.Try | ast.TryStar

ELSE_OWNER_TYPES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.TryStar)


def else_keyword(owner: ElseOwner) -> ElseStatement:
    if isinstance(owner, ast.If):
        return 'if'

    if isinstance(owner, ast.While):
        return 'while'

    if isinstance(owner, (ast.For, ast.AsyncFor)):
        return 'for'

    return 'try'


def else_branch_of(owner: ElseOwner) -> list[ast.stmt]:
    if isinstance(owner, ast.If) and elif_branch(owner) is not None:
        return []
    return owner.orelse


def is_true_constant(expression: ast.expr) -> bool:
    return isinstance(expression, ast.Constant) and expression.value is True


@dataclass(slots=True, kw_only=True, frozen=True)
class ElseBranchDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ELSE_OWNER_TYPES):
            return

        if branch := else_branch_of(node):
            detail = ElseBranch(statement=else_keyword(node))
            yield Fact(line=branch[0].lineno, symbol=symbol_of(node, ancestors), detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class WhileTrueDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.While) and is_true_constant(node.test):
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=WhileTrue())


@dataclass(slots=True, kw_only=True, frozen=True)
class BreakInLoopDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Break):
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=BreakInLoop())


@dataclass(slots=True, kw_only=True, frozen=True)
class ReturnInLoopDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Return) and is_within_loop_body(node, ancestors):
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=ReturnInLoop())


@dataclass(slots=True, kw_only=True, frozen=True)
class MatchStatementDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Match):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=MatchStatement())


@dataclass(slots=True, kw_only=True, frozen=True)
class DelStatementDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Delete):
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=DelStatement())


def create_control_flow_detectors() -> tuple[NodeDetector, ...]:
    return (
        ElseBranchDetector(),
        WhileTrueDetector(),
        BreakInLoopDetector(),
        ReturnInLoopDetector(),
        MatchStatementDetector(),
        DelStatementDetector(),
    )
