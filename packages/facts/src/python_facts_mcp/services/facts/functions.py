"""Function shapes: parameters, statements, block nesting depth and mutable defaults."""

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.shape_records import FunctionShape, MutableDefault
from python_facts_mcp.services.facts.shapes import elif_branch, is_mutable_value
from python_facts_mcp.services.facts.traversal import enclosing_class, symbol_of
from python_facts_mcp.services.parsing.syntax import (
    FUNCTION_TYPES,
    SCOPE_TYPES,
    count_parameters,
    count_statements,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain
    from python_facts_mcp.services.parsing.syntax import FunctionDefinition

BLOCK_TYPES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.TryStar,
    ast.With,
    ast.AsyncWith,
    ast.Match,
)
MUTABLE_DEFAULT_CONSTRUCTORS = frozenset({'list', 'dict', 'set'})


def opens_nested_block(parent: ast.AST, child: ast.AST) -> bool:
    if not isinstance(child, BLOCK_TYPES):
        return False
    return not isinstance(parent, ast.If) or elif_branch(parent) is not child


def block_depth(node: ast.AST) -> int:
    children = (child for child in ast.iter_child_nodes(node) if not isinstance(child, SCOPE_TYPES))
    depths = (block_depth(child) + int(opens_nested_block(node, child)) for child in children)
    return max(depths, default=0)


def describe_function_shape(
    function: FunctionDefinition, ancestors: AncestorChain
) -> FunctionShape:
    counts = count_parameters(function, enclosing_class(ancestors))
    return FunctionShape(
        parameters=counts.parameters,
        positional=counts.positional,
        statements=count_statements(function),
        max_depth=block_depth(function),
        is_async=isinstance(function, ast.AsyncFunctionDef),
        returns_annotated=function.returns is not None,
    )


def default_values(function: FunctionDefinition) -> tuple[ast.expr, ...]:
    keyword_defaults = (item for item in function.args.kw_defaults if item is not None)
    return (*function.args.defaults, *keyword_defaults)


@dataclass(slots=True, kw_only=True, frozen=True)
class FunctionShapeDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, FUNCTION_TYPES):
            shape = describe_function_shape(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=shape)


@dataclass(slots=True, kw_only=True, frozen=True)
class MutableDefaultDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, FUNCTION_TYPES):
            return

        symbol = symbol_of(node, ancestors)
        for value in default_values(node):
            if is_mutable_value(value, MUTABLE_DEFAULT_CONSTRUCTORS):
                yield Fact(line=value.lineno, symbol=symbol, detail=MutableDefault())


def create_function_shape_detectors() -> tuple[NodeDetector, ...]:
    return (FunctionShapeDetector(), MutableDefaultDetector())
