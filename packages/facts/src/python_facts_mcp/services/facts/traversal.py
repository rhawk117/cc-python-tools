"""One ancestor-aware walk over a tree, and the symbol each visited node belongs to."""

import ast
from typing import TYPE_CHECKING

from python_facts_mcp.services.parsing.syntax import DEFINITION_TYPES, SCOPE_TYPES

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain, Fact
    from python_facts_mcp.services.parsing.syntax import FunctionDefinition

type VisitedNode = tuple[ast.AST, AncestorChain]
type Definition = ast.ClassDef | FunctionDefinition


def walk_with_ancestors(node: ast.AST, ancestors: AncestorChain = ()) -> Iterator[VisitedNode]:
    yield node, ancestors
    lineage = (*ancestors, node)
    for child in ast.iter_child_nodes(node):
        yield from walk_with_ancestors(child, lineage)


def run_detectors(tree: ast.AST, detectors: tuple[NodeDetector, ...]) -> Iterator[Fact]:
    for node, ancestors in walk_with_ancestors(tree):
        for detector in detectors:
            yield from detector.detect(node, ancestors)


def enclosing_symbol(ancestors: AncestorChain) -> str | None:
    names = [node.name for node in ancestors if isinstance(node, DEFINITION_TYPES)]
    return '.'.join(names) or None


def qualified_name(definition: Definition, ancestors: AncestorChain) -> str:
    if (outer := enclosing_symbol(ancestors)) is None:
        return definition.name
    return f'{outer}.{definition.name}'


def symbol_of(node: ast.AST, ancestors: AncestorChain) -> str | None:
    if isinstance(node, DEFINITION_TYPES):
        return qualified_name(node, ancestors)
    return enclosing_symbol(ancestors)


def enclosing_class(ancestors: AncestorChain) -> ast.ClassDef | None:
    parent = ancestors[-1] if ancestors else None
    if isinstance(parent, ast.ClassDef):
        return parent
    return None


def ancestors_within_scope(ancestors: AncestorChain) -> AncestorChain:
    boundaries = (index for index, node in enumerate(ancestors) if isinstance(node, SCOPE_TYPES))
    innermost = max(boundaries, default=-1)
    return ancestors[innermost + 1 :]
