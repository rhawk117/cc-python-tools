"""Top-level symbols per module, each module's name scope, and the targeted scopes."""

import ast
from itertools import chain, filterfalse
from types import MappingProxyType
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.call_views import LeftOutModule
from python_facts_mcp.schemas.calls import ModuleScope, SymbolDefinition, TargetedProject
from python_facts_mcp.schemas.sources import UnreadableSource
from python_facts_mcp.services.parsing.sources import TOO_DEEP_MESSAGE
from python_facts_mcp.services.parsing.syntax import DEFINITION_TYPES, FUNCTION_TYPES, dotted_name

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from python_facts_mcp.schemas.calls import SymbolKind
    from python_facts_mcp.schemas.imports import ImportGraph, ProjectIndex
    from python_facts_mcp.schemas.sources import ParsedModule


def is_dunder(name: str) -> bool:
    return name.startswith('__') and name.endswith('__')


def assignment_targets(statement: ast.stmt) -> tuple[ast.expr, ...]:
    if isinstance(statement, ast.Assign):
        return tuple(statement.targets)

    if isinstance(statement, ast.AnnAssign):
        return (statement.target,)

    if isinstance(statement, ast.TypeAlias):
        return (statement.name,)

    return ()


def statement_names(statement: ast.stmt) -> tuple[str, ...]:
    if isinstance(statement, DEFINITION_TYPES):
        return (statement.name,)

    targets = assignment_targets(statement)
    return tuple(target.id for target in targets if isinstance(target, ast.Name))


def statement_kind(statement: ast.stmt) -> SymbolKind:
    if isinstance(statement, FUNCTION_TYPES):
        return 'function'

    if isinstance(statement, ast.ClassDef):
        return 'class'

    return 'constant'


def define_statement_symbols(
    statement: ast.stmt, module_name: str, path: str
) -> tuple[SymbolDefinition, ...]:
    kind = statement_kind(statement)
    names = (name for name in statement_names(statement) if not is_dunder(name))
    return tuple(
        SymbolDefinition(module=module_name, path=path, name=name, kind=kind, line=statement.lineno)
        for name in names
    )


def top_level_symbols(module: ParsedModule, module_name: str) -> tuple[SymbolDefinition, ...]:
    path = module.source.path
    defined = (
        define_statement_symbols(statement, module_name, path) for statement in module.tree.body
    )
    return tuple(chain.from_iterable(defined))


def build_scope(name: str, module: ParsedModule, graph: ImportGraph) -> ModuleScope:
    return ModuleScope(
        name=name,
        module=module,
        bindings=graph.bindings_in(name),
        symbols=top_level_symbols(module, name),
    )


def scope_project(project: Iterable[ParsedModule], graph: ImportGraph) -> Mapping[str, ModuleScope]:
    by_path = {module.source.path: module for module in project}
    refs = (ref for ref in graph.modules.values() if ref.path in by_path)
    scopes = (build_scope(ref.name, by_path[ref.path], graph) for ref in refs)
    return MappingProxyType({scope.name: scope for scope in scopes})


def can_walk_references(module: ParsedModule) -> bool:
    attributes = (node for node in ast.walk(module.tree) if isinstance(node, ast.Attribute))
    try:
        tuple(map(dotted_name, attributes))
    except RecursionError:
        return False
    return True


def select_targets(index: ProjectIndex, target_paths: frozenset[str]) -> TargetedProject:
    modules = index.sources.modules
    too_deep = tuple(filterfalse(can_walk_references, modules))
    walkable = tuple(module for module in modules if module not in too_deep)
    scopes = scope_project(walkable, index.graph)
    ordered = (scopes[name] for name in sorted(scopes))
    targets = tuple(scope for scope in ordered if scope.path in target_paths)
    reported = (
        *index.sources.unreadable,
        *(
            UnreadableSource(path=module.source.path, line=None, reason=TOO_DEEP_MESSAGE)
            for module in too_deep
        ),
    )
    unreadable = tuple(item for item in reported if item.path in target_paths)
    return TargetedProject(scopes=scopes, targets=targets, unreadable=unreadable)


def list_left_out(graph: ImportGraph) -> tuple[LeftOutModule, ...]:
    return tuple(
        LeftOutModule(path=ref.path, module=ref.name, kept_path=graph.modules[ref.name].path)
        for ref in graph.left_out
    )


def list_left_out_definers(index: ProjectIndex, requested: str) -> tuple[str, ...]:
    names = {ref.path: ref.name for ref in index.graph.left_out}
    modules = (module for module in index.sources.modules if module.source.path in names)
    defined = (top_level_symbols(module, names[module.source.path]) for module in modules)
    matching = (item for item in chain.from_iterable(defined) if item.matches(requested))
    return tuple(sorted({item.path for item in matching}))
