"""Records for function, control flow, class and annotation shapes."""

from typing import Literal

from pydantic import BaseModel


class FunctionShape(BaseModel, frozen=True):
    parameters: int
    positional: int
    statements: int
    max_depth: int
    is_async: bool
    returns_annotated: bool
    kind: Literal['function_shape'] = 'function_shape'


class MutableDefault(BaseModel, frozen=True):
    kind: Literal['mutable_default'] = 'mutable_default'


type ElseStatement = Literal['if', 'while', 'for', 'try']


class ElseBranch(BaseModel, frozen=True):
    statement: ElseStatement
    kind: Literal['else_branch'] = 'else_branch'


class WhileTrue(BaseModel, frozen=True):
    kind: Literal['while_true'] = 'while_true'


class BreakInLoop(BaseModel, frozen=True):
    kind: Literal['break_in_loop'] = 'break_in_loop'


class ReturnInLoop(BaseModel, frozen=True):
    kind: Literal['return_in_loop'] = 'return_in_loop'


class MatchStatement(BaseModel, frozen=True):
    kind: Literal['match_statement'] = 'match_statement'


class DelStatement(BaseModel, frozen=True):
    kind: Literal['del_statement'] = 'del_statement'


class StaticMethod(BaseModel, frozen=True):
    kind: Literal['staticmethod'] = 'staticmethod'


class ClassMethod(BaseModel, frozen=True):
    returns_cls_call: bool
    kind: Literal['classmethod'] = 'classmethod'


class PrivateClass(BaseModel, frozen=True):
    kind: Literal['private_class'] = 'private_class'


class ConstantFlag(BaseModel, frozen=True):
    value: bool
    kind: Literal['constant'] = 'constant'


class ExpressionFlag(BaseModel, frozen=True):
    source: str
    kind: Literal['expression'] = 'expression'


type DataclassFlag = ConstantFlag | ExpressionFlag


class DataclassDecorator(BaseModel, frozen=True):
    frozen: DataclassFlag
    slots: DataclassFlag
    kw_only: DataclassFlag
    kind: Literal['dataclass'] = 'dataclass'


class ProtocolClass(BaseModel, frozen=True):
    kind: Literal['protocol'] = 'protocol'


class RuntimeCheckable(BaseModel, frozen=True):
    kind: Literal['runtime_checkable'] = 'runtime_checkable'


class AbcBase(BaseModel, frozen=True):
    kind: Literal['abc_base'] = 'abc_base'


class HandwrittenInit(BaseModel, frozen=True):
    statements: int
    exception_class: bool
    kind: Literal['handwritten_init'] = 'handwritten_init'


class PostInit(BaseModel, frozen=True):
    statements: int
    kind: Literal['post_init'] = 'post_init'


class ClassVarAnnotation(BaseModel, frozen=True):
    in_dataclass: bool
    kind: Literal['classvar'] = 'classvar'


class OperatorOverload(BaseModel, frozen=True):
    operator: str
    kind: Literal['operator_overload'] = 'operator_overload'


class InlineAnnotated(BaseModel, frozen=True):
    kind: Literal['inline_annotated'] = 'inline_annotated'


class FutureAnnotations(BaseModel, frozen=True):
    kind: Literal['future_annotations'] = 'future_annotations'


class AnyAnnotation(BaseModel, frozen=True):
    kind: Literal['any_annotation'] = 'any_annotation'


class TypeAliasAnnotation(BaseModel, frozen=True):
    kind: Literal['typealias_annotation'] = 'typealias_annotation'
