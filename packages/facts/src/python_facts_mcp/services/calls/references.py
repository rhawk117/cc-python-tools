"""Resolving names and attribute chains to target symbols, and locating each use."""

import ast
from collections import defaultdict
from itertools import chain
from types import MappingProxyType
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.calls import Reference, SymbolUsage
from python_facts_mcp.services.calls.scoping import create_name_resolver, map_parents, walk_ancestry
from python_facts_mcp.services.parsing.syntax import annotation_of, dotted_name

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Mapping

    from python_facts_mcp.schemas.calls import (
        ModuleScope,
        ReferenceContext,
        SymbolDefinition,
        TargetedProject,
    )
    from python_facts_mcp.services.calls.scoping import NameResolver, ParentMap

type ReferenceNode = ast.Name | ast.Attribute
type FoundReference = tuple[str, Reference]
type ReferenceIndex = Mapping[str, tuple[Reference, ...]]


def is_inside_annotation(node: ast.AST, parents: ParentMap) -> bool:
    ancestry = walk_ancestry(node, parents)
    return any(annotation_of(parent) is child for child, parent in ancestry)


def classify_context(node: ReferenceNode, parents: ParentMap) -> ReferenceContext:
    parent = parents.get(node)
    if isinstance(parent, ast.Call) and parent.func is node:
        return 'call'

    if is_inside_annotation(node, parents):
        return 'annotation'

    return 'name'


def qualify_node(node: ReferenceNode, resolver: NameResolver) -> str | None:
    dotted = dotted_name(node)
    if dotted is None:
        return None

    head, separator, tail = dotted.partition('.')
    origin = resolver.find_origin(head, node)
    if origin is None:
        return None

    return f'{origin}{separator}{tail}'


def select_loaded_references(nodes: Iterable[ast.AST]) -> Iterator[ReferenceNode]:
    candidates = (node for node in nodes if isinstance(node, ast.Name | ast.Attribute))
    return (node for node in candidates if isinstance(node.ctx, ast.Load))


def collect_name_references(scope: ModuleScope, wanted: frozenset[str]) -> Iterator[FoundReference]:
    parents = map_parents(scope.module.tree)
    resolver = create_name_resolver(scope, parents)
    for node in select_loaded_references(parents):
        qualified = qualify_node(node, resolver)
        if qualified is None or qualified not in wanted:
            continue

        context = classify_context(node, parents)
        yield qualified, Reference(path=scope.path, line=node.lineno, context=context)


def collect_import_references(
    scope: ModuleScope, wanted: frozenset[str]
) -> Iterator[FoundReference]:
    matching = (item for item in scope.bindings if item.bound_name in wanted)
    for item in matching:
        reference = Reference(path=scope.path, line=item.line, context='import')
        yield item.bound_name, reference


def collect_references(scope: ModuleScope, wanted: frozenset[str]) -> Iterator[FoundReference]:
    yield from collect_import_references(scope, wanted)
    yield from collect_name_references(scope, wanted)


def group_references(found: Iterable[FoundReference]) -> ReferenceIndex:
    grouped: defaultdict[str, list[Reference]] = defaultdict(list)
    for qualified, reference in found:
        grouped[qualified].append(reference)

    ordered = {name: tuple(sorted(items)) for name, items in grouped.items()}
    return MappingProxyType(ordered)


def index_references(
    definitions: Iterable[SymbolDefinition], scopes: Iterable[ModuleScope]
) -> ReferenceIndex:
    wanted = frozenset(item.qualified_name for item in definitions)
    found = chain.from_iterable(collect_references(scope, wanted) for scope in scopes)
    return group_references(found)


def describe_symbol_usage(
    definitions: Iterable[SymbolDefinition], references: ReferenceIndex
) -> tuple[SymbolUsage, ...]:
    return tuple(
        SymbolUsage(definition=item, references=references.get(item.qualified_name, ()))
        for item in definitions
    )


def find_symbol_usages(project: TargetedProject, name: str) -> tuple[SymbolUsage, ...]:
    matching = tuple(item for item in project.definitions if item.matches(name))
    references = index_references(matching, project.scopes.values())
    return describe_symbol_usage(matching, references)
