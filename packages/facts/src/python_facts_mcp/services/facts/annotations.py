"""Annotation shapes: inline Annotated, postponed evaluation, Any and TypeAlias."""

import ast
from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.shape_records import (
    AnyAnnotation,
    FutureAnnotations,
    InlineAnnotated,
    TypeAliasAnnotation,
)
from python_facts_mcp.services.facts.traversal import enclosing_class, symbol_of
from python_facts_mcp.services.parsing.syntax import annotation_of, terminal_name

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain


def references_to(name: str, annotation: ast.expr | None) -> Iterator[ast.Name | ast.Attribute]:
    nodes = () if annotation is None else ast.walk(annotation)
    references = (item for item in nodes if isinstance(item, (ast.Name, ast.Attribute)))
    return (item for item in references if terminal_name(item) == name)


@dataclass(slots=True, kw_only=True, frozen=True)
class InlineAnnotatedDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.AnnAssign) and enclosing_class(ancestors) is None:
            return

        for item in references_to('Annotated', annotation_of(node)):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=item.lineno, symbol=symbol, detail=InlineAnnotated())


@dataclass(slots=True, kw_only=True, frozen=True)
class FutureAnnotationsDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ast.ImportFrom) or node.module != '__future__':
            return

        if 'annotations' in (alias.name for alias in node.names):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=FutureAnnotations())


@dataclass(slots=True, kw_only=True, frozen=True)
class AnyAnnotationDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        for item in references_to('Any', annotation_of(node)):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=item.lineno, symbol=symbol, detail=AnyAnnotation())


@dataclass(slots=True, kw_only=True, frozen=True)
class TypeAliasDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.AnnAssign) and terminal_name(node.annotation) == 'TypeAlias':
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=TypeAliasAnnotation())


def create_annotation_detectors() -> tuple[NodeDetector, ...]:
    return (
        InlineAnnotatedDetector(),
        FutureAnnotationsDetector(),
        AnyAnnotationDetector(),
        TypeAliasDetector(),
    )
