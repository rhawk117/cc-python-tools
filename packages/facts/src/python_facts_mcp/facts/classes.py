"""Class shapes: decorators, bases, special methods and class-level annotations."""

import ast
from dataclasses import dataclass
from itertools import product
from typing import TYPE_CHECKING

from python_facts_mcp.facts.report import Fact
from python_facts_mcp.facts.shape_records import (
    AbcBase,
    ClassMethod,
    ClassVarAnnotation,
    ConstantFlag,
    DataclassDecorator,
    ExpressionFlag,
    HandwrittenInit,
    OperatorOverload,
    PostInit,
    PrivateClass,
    ProtocolClass,
    RuntimeCheckable,
    StaticMethod,
)
from python_facts_mcp.facts.traversal import enclosing_class, symbol_of
from python_facts_mcp.parsing.syntax import (
    FUNCTION_TYPES,
    count_statements,
    descendants_in_scope,
    find_decorator,
    terminal_name,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_facts_mcp.facts.report import AncestorChain, NodeDetector
    from python_facts_mcp.facts.shape_records import DataclassFlag
    from python_facts_mcp.parsing.syntax import FunctionDefinition

EXCEPTION_NAME_SUFFIXES = ('Error', 'Exception')
BINARY_OPERATOR_NAMES = (
    'add',
    'sub',
    'mul',
    'matmul',
    'truediv',
    'floordiv',
    'mod',
    'pow',
    'lshift',
    'rshift',
    'and',
    'xor',
    'or',
)
ARITHMETIC_DUNDERS = frozenset({
    *(f'__{prefix}{name}__' for prefix, name in product(('', 'r', 'i'), BINARY_OPERATOR_NAMES)),
    '__divmod__',
    '__rdivmod__',
    '__neg__',
    '__pos__',
    '__abs__',
    '__invert__',
})
COMPARISON_DUNDERS = frozenset({'__eq__', '__ne__', '__lt__', '__le__', '__gt__', '__ge__'})
CONTAINER_DUNDERS = frozenset({
    '__len__',
    '__getitem__',
    '__setitem__',
    '__delitem__',
    '__contains__',
    '__iter__',
    '__reversed__',
    '__missing__',
})
OPERATOR_DUNDERS = ARITHMETIC_DUNDERS | COMPARISON_DUNDERS | CONTAINER_DUNDERS | {'__call__'}


def subscript_base(expression: ast.expr) -> ast.expr:
    return expression.value if isinstance(expression, ast.Subscript) else expression


def base_names(class_def: ast.ClassDef) -> tuple[str, ...]:
    names = (terminal_name(subscript_base(base)) for base in class_def.bases)
    return tuple(filter(None, names))


def metaclass_name(class_def: ast.ClassDef) -> str | None:
    keywords = (item for item in class_def.keywords if item.arg == 'metaclass')
    metaclass = next(keywords, None)
    return None if metaclass is None else terminal_name(metaclass.value)


def is_exception_class(class_def: ast.ClassDef) -> bool:
    return any(name.endswith(EXCEPTION_NAME_SUFFIXES) for name in base_names(class_def))


def first_positional_name(function: FunctionDefinition) -> str | None:
    positional = (*function.args.posonlyargs, *function.args.args)
    return next((argument.arg for argument in positional), None)


def is_call_to_name(expression: ast.expr | None, name: str | None) -> bool:
    callee = expression.func if isinstance(expression, ast.Call) else None
    return isinstance(callee, ast.Name) and callee.id == name


def returns_receiver_call(method: FunctionDefinition) -> bool:
    receiver = first_positional_name(method)
    returns = (item for item in descendants_in_scope(method) if isinstance(item, ast.Return))
    return any(is_call_to_name(item.value, receiver) for item in returns)


def dataclass_flag(decorator: ast.expr, flag: str) -> DataclassFlag:
    keywords = decorator.keywords if isinstance(decorator, ast.Call) else []
    value = next((item.value for item in keywords if item.arg == flag), None)
    if value is None:
        return ConstantFlag(value=False)

    if isinstance(value, ast.Constant) and isinstance(value.value, bool):
        return ConstantFlag(value=value.value)

    return ExpressionFlag(source=ast.unparse(value))


@dataclass(slots=True, kw_only=True, frozen=True)
class StaticMethodDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if decorator := find_decorator(node, 'staticmethod'):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=decorator.lineno, symbol=symbol, detail=StaticMethod())


@dataclass(slots=True, kw_only=True, frozen=True)
class ClassMethodDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        decorator = find_decorator(node, 'classmethod')
        if decorator and isinstance(node, FUNCTION_TYPES):
            detail = ClassMethod(returns_cls_call=returns_receiver_call(node))
            symbol = symbol_of(node, ancestors)
            yield Fact(line=decorator.lineno, symbol=symbol, detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class PrivateClassDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.ClassDef) and node.name.startswith('_'):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=PrivateClass())


@dataclass(slots=True, kw_only=True, frozen=True)
class DataclassDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if decorator := find_decorator(node, 'dataclass'):
            detail = DataclassDecorator(
                frozen=dataclass_flag(decorator, 'frozen'),
                slots=dataclass_flag(decorator, 'slots'),
                kw_only=dataclass_flag(decorator, 'kw_only'),
            )
            symbol = symbol_of(node, ancestors)
            yield Fact(line=decorator.lineno, symbol=symbol, detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class ProtocolDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if isinstance(node, ast.ClassDef) and 'Protocol' in base_names(node):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=ProtocolClass())


@dataclass(slots=True, kw_only=True, frozen=True)
class RuntimeCheckableDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if decorator := find_decorator(node, 'runtime_checkable'):
            symbol = symbol_of(node, ancestors)
            yield Fact(line=decorator.lineno, symbol=symbol, detail=RuntimeCheckable())


@dataclass(slots=True, kw_only=True, frozen=True)
class AbcBaseDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        if not isinstance(node, ast.ClassDef):
            return

        if 'ABC' in base_names(node) or metaclass_name(node) == 'ABCMeta':
            symbol = symbol_of(node, ancestors)
            yield Fact(line=node.lineno, symbol=symbol, detail=AbcBase())


@dataclass(slots=True, kw_only=True, frozen=True)
class HandwrittenInitDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        owner = enclosing_class(ancestors)
        if owner is None or not isinstance(node, FUNCTION_TYPES) or node.name != '__init__':
            return

        detail = HandwrittenInit(
            statements=count_statements(node),
            exception_class=is_exception_class(owner),
        )
        yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class PostInitDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        owner = enclosing_class(ancestors)
        if owner is None or not isinstance(node, FUNCTION_TYPES) or node.name != '__post_init__':
            return

        detail = PostInit(statements=count_statements(node))
        yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class ClassVarDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        owner = enclosing_class(ancestors)
        if owner is None or not isinstance(node, ast.AnnAssign):
            return

        if terminal_name(subscript_base(node.annotation)) == 'ClassVar':
            in_dataclass = find_decorator(owner, 'dataclass') is not None
            detail = ClassVarAnnotation(in_dataclass=in_dataclass)
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=detail)


@dataclass(slots=True, kw_only=True, frozen=True)
class OperatorOverloadDetector:
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]:
        owner = enclosing_class(ancestors)
        if owner is None or not isinstance(node, FUNCTION_TYPES):
            return

        if node.name in OPERATOR_DUNDERS:
            detail = OperatorOverload(operator=node.name)
            yield Fact(line=node.lineno, symbol=symbol_of(node, ancestors), detail=detail)


def create_class_detectors() -> tuple[NodeDetector, ...]:
    return (
        StaticMethodDetector(),
        ClassMethodDetector(),
        PrivateClassDetector(),
        DataclassDetector(),
        ProtocolDetector(),
        RuntimeCheckableDetector(),
        AbcBaseDetector(),
        HandwrittenInitDetector(),
        PostInitDetector(),
        ClassVarDetector(),
        OperatorOverloadDetector(),
    )
