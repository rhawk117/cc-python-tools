"""Which import or definition a name means at one place in a module, by Python's scoping rules."""

import ast
from collections import defaultdict
from dataclasses import dataclass
from itertools import chain, repeat
from types import MappingProxyType
from typing import TYPE_CHECKING

from python_facts_mcp.services.parsing.syntax import DEFINITION_TYPES, SCOPE_TYPES

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from python_facts_mcp.schemas.calls import ModuleScope

type ParentMap = Mapping[ast.AST, ast.AST]
type ImportOrigins = Mapping[tuple[int, str], str]

COMPREHENSION_TYPES = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)
LEXICAL_TYPES = (*SCOPE_TYPES, *COMPREHENSION_TYPES)


def map_parents(tree: ast.Module) -> ParentMap:
    links = (zip(ast.iter_child_nodes(node), repeat(node)) for node in ast.walk(tree))
    return MappingProxyType(dict(chain.from_iterable(links)))


def walk_ancestry(node: ast.AST, parents: ParentMap) -> Iterator[tuple[ast.AST, ast.AST]]:
    child = node
    while (parent := parents.get(child)) is not None:
        yield child, parent
        child = parent


def is_interior(node: ast.AST, child: ast.AST, scope: ast.AST) -> bool:
    if isinstance(scope, COMPREHENSION_TYPES):
        return node not in ast.walk(scope.generators[0].iter)

    if isinstance(node, ast.arg) and isinstance(child, ast.arguments):
        return True

    if isinstance(scope, ast.Lambda):
        return child is scope.body

    return isinstance(scope, DEFINITION_TYPES) and child in scope.body


def enclosing_scopes(node: ast.AST, parents: ParentMap) -> Iterator[ast.AST]:
    return (
        parent
        for child, parent in walk_ancestry(node, parents)
        if isinstance(parent, LEXICAL_TYPES) and is_interior(node, child, parent)
    )


def find_owner(node: ast.AST, parents: ParentMap) -> ast.AST | None:
    scopes = enclosing_scopes(node, parents)
    if isinstance(parents.get(node), ast.NamedExpr):
        scopes = (item for item in scopes if not isinstance(item, COMPREHENSION_TYPES))

    return next(scopes, None)


def bound_names(node: ast.AST) -> tuple[str, ...]:
    if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
        return (node.id,)

    if isinstance(node, ast.arg):
        return (node.arg,)

    if isinstance(node, ast.Import | ast.ImportFrom):
        return tuple(item.asname or item.name.partition('.')[0] for item in node.names)

    if isinstance(node, ast.MatchMapping) and node.rest:
        return (node.rest,)

    named_types = (*DEFINITION_TYPES, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)
    if isinstance(node, named_types) and node.name:
        return (node.name,)

    return ()


def imported_names(node: ast.AST, origins: ImportOrigins) -> Iterator[tuple[str, str]]:
    if not isinstance(node, ast.Import | ast.ImportFrom):
        return iter(())

    return ((name, origins[node.lineno, name]) for name in bound_names(node))


@dataclass(slots=True, kw_only=True, frozen=True)
class ScopeNames:
    local: frozenset[str]
    declared_global: frozenset[str]
    imported: Mapping[str, str]

    def claims(self, name: str) -> bool:
        return name in self.local or name in self.declared_global


def describe_scope(nodes: Sequence[ast.AST], origins: ImportOrigins) -> ScopeNames:
    globals_ = (node for node in nodes if isinstance(node, ast.Global))
    declared_global = frozenset(chain.from_iterable(node.names for node in globals_))
    nonlocals = (node for node in nodes if isinstance(node, ast.Nonlocal))
    declared_nonlocal = frozenset(chain.from_iterable(node.names for node in nonlocals))
    bound = frozenset(chain.from_iterable(map(bound_names, nodes)))
    imported = chain.from_iterable(imported_names(node, origins) for node in nodes)
    return ScopeNames(
        local=bound - declared_global - declared_nonlocal,
        declared_global=declared_global,
        imported=MappingProxyType(dict(imported)),
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class NameResolver:
    parents: ParentMap
    functions: Mapping[ast.AST, ScopeNames]
    module_names: Mapping[str, str]

    def find_origin(self, name: str, node: ast.AST) -> str | None:
        claiming = (
            names
            for scope in enclosing_scopes(node, self.parents)
            if (names := self.functions.get(scope)) and names.claims(name)
        )
        names = next(claiming, None)
        if names is None or name in names.declared_global:
            return self.module_names.get(name)

        return names.imported.get(name)


def create_name_resolver(module: ModuleScope, parents: ParentMap) -> NameResolver:
    owned: defaultdict[ast.AST | None, list[ast.AST]] = defaultdict(list)
    for node in parents:
        owned[find_owner(node, parents)].append(node)

    origins = {(item.line, item.local_name): item.bound_name for item in module.bindings}
    top_level = describe_scope(owned.pop(None, []), origins)
    functions = {
        owner: describe_scope(nodes, origins)
        for owner, nodes in owned.items()
        if owner is not None and not isinstance(owner, ast.ClassDef)
    }
    defined = {item.name: item.qualified_name for item in module.symbols}
    module_names = {**module.local_names, **top_level.imported, **defined}
    return NameResolver(
        parents=parents,
        functions=MappingProxyType(functions),
        module_names=MappingProxyType(module_names),
    )
