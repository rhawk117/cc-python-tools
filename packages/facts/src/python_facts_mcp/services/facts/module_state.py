"""Module-level and process state: globals, import-time calls, sys.path, os.environ."""

import ast
from dataclasses import dataclass
from itertools import pairwise
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.facts import Fact
from python_facts_mcp.schemas.module_records import (
    GlobalStatement,
    LambdaInCollection,
    ModuleLevelCall,
    MutableModuleGlobal,
    OsEnviron,
    SysPathMutation,
)
from python_facts_mcp.services.facts.shapes import is_in_body, is_mutable_value
from python_facts_mcp.services.facts.traversal import symbol_of
from python_facts_mcp.services.parsing.syntax import SCOPE_TYPES, dotted_name, subscript_base

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.core.interfaces import NodeDetector
    from python_facts_mcp.schemas.facts import AncestorChain

type Assignment = ast.Assign | ast.AnnAssign

MUTABLE_GLOBAL_CONSTRUCTORS = frozenset({
    'dict',
    'list',
    'set',
    'defaultdict',
    'OrderedDict',
    'deque',
    'collections.defaultdict',
    'collections.OrderedDict',
    'collections.deque',
})
SYS_PATH_METHODS = frozenset({'append', 'extend', 'insert', 'remove', 'pop', 'clear'})
COLLECTION_DISPLAY_TYPES = (ast.Dict, ast.List, ast.Set, ast.Tuple)
ASSIGNMENT_TYPES = (ast.Assign, ast.AnnAssign)


def is_module_level(ancestors: AncestorChain) -> bool:
    return not any(isinstance(node, SCOPE_TYPES) for node in ancestors)


def bound_names(statement: Assignment) -> tuple[str, ...]:
    targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
    return tuple(target.id for target in targets if isinstance(target, ast.Name))


def assigns_mutable_value(statement: Assignment) -> bool:
    value = statement.value
    return value is not None and is_mutable_value(value, MUTABLE_GLOBAL_CONSTRUCTORS)


def is_main_guard(statement: ast.If) -> bool:
    test = statement.test
    if not isinstance(test, ast.Compare) or not isinstance(test.ops[0], ast.Eq):
        return False
    operands = (test.left, *test.comparators)
    names = {item.id for item in operands if isinstance(item, ast.Name)}
    texts = {item.value for item in operands if isinstance(item, ast.Constant)}
    return names == {'__name__'} and texts == {'__main__'}


def is_under_main_guard(node: ast.AST, ancestors: AncestorChain) -> bool:
    lineage = pairwise((*ancestors, node))
    return any(
        isinstance(parent, ast.If) and is_main_guard(parent) and is_in_body(child, parent)
        for parent, child in lineage
    )


def expression_call(node: ast.AST) -> ast.Call | None:
    value = node.value if isinstance(node, ast.Expr) else None
    if isinstance(value, ast.Call):
        return value
    return None


def rebound_targets(node: ast.AST) -> list[ast.expr]:
    if isinstance(node, (ast.Assign, ast.Delete)):
        return node.targets
    if isinstance(node, (ast.AugAssign, ast.AnnAssign)):
        return [node.target]
    return []


def is_sys_path_reference(expression: ast.expr) -> bool:
    return dotted_name(subscript_base(expression)) == 'sys.path'


def is_sys_path_method(callee: ast.expr) -> bool:
    if not isinstance(callee, ast.Attribute) or callee.attr not in SYS_PATH_METHODS:
        return False
    return dotted_name(callee.value) == 'sys.path'


@dataclass(slots=True, kw_only=True, frozen=True)
class MutableModuleGlobalDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ASSIGNMENT_TYPES) or not assigns_mutable_value(node):
            return

        if not is_module_level(ancestors):
            return

        symbol = symbol_of(node, ancestors)
        for name in bound_names(node):
            yield Fact(line=node.lineno, symbol=symbol, detail=MutableModuleGlobal(name=name))


@dataclass(slots=True, kw_only=True, frozen=True)
class GlobalStatementDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Global):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=GlobalStatement())


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleLevelCallDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        call = expression_call(node)
        if call is None or not is_module_level(ancestors):
            return

        if is_under_main_guard(node, ancestors):
            return

        detail = ModuleLevelCall(call=ast.unparse(call.func))
        yield Fact(line=call.lineno, symbol=symbol_of(node, ancestors), detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class SysPathRebindingDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        targets = rebound_targets(node)
        if isinstance(node, ast.stmt) and any(map(is_sys_path_reference, targets)):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=SysPathMutation())


@dataclass(slots=True, kw_only=True, frozen=True)
class SysPathMethodCallDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Call) and is_sys_path_method(node.func):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=SysPathMutation())


@dataclass(slots=True, kw_only=True, frozen=True)
class OsEnvironDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.Attribute) and dotted_name(node) == 'os.environ':
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=OsEnviron())


@dataclass(slots=True, kw_only=True, frozen=True)
class LambdaInCollectionDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        parent = ancestors[-1] if ancestors else None
        if isinstance(node, ast.Lambda) and isinstance(parent, COLLECTION_DISPLAY_TYPES):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=LambdaInCollection())


def create_module_state_detectors() -> tuple[NodeDetector, ...]:
    return (
        MutableModuleGlobalDetector(),
        GlobalStatementDetector(),
        ModuleLevelCallDetector(),
        SysPathRebindingDetector(),
        SysPathMethodCallDetector(),
        OsEnvironDetector(),
        LambdaInCollectionDetector(),
    )
