"""The fact, the per-file group, the whole report and the two collector Protocols."""

from collections import Counter
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from pydantic import BaseModel, computed_field
from python_facts_mcp.facts.module_records import (
    AsyncioGather,
    AsyncioToThread,
    Comment,
    Docstring,
    ExceptionBaseHandler,
    GlobalStatement,
    LambdaInCollection,
    ModuleLevelCall,
    MutableModuleGlobal,
    OsEnviron,
    RaiseWithoutCause,
    SysPathMutation,
    TryBlock,
)
from python_facts_mcp.facts.shape_records import (
    AbcBase,
    AnyAnnotation,
    BreakInLoop,
    ClassMethod,
    ClassVarAnnotation,
    DataclassDecorator,
    DelStatement,
    ElseBranch,
    FunctionShape,
    FutureAnnotations,
    HandwrittenInit,
    InlineAnnotated,
    MatchStatement,
    MutableDefault,
    OperatorOverload,
    PostInit,
    PrivateClass,
    ProtocolClass,
    ReturnInLoop,
    RuntimeCheckable,
    StaticMethod,
    TypeAliasAnnotation,
    WhileTrue,
)
from python_facts_mcp.parsing.sources import UnparsableSource

if TYPE_CHECKING:
    import ast
    from collections.abc import Iterator

    from python_facts_mcp.parsing.sources import ParsedModule

type AncestorChain = tuple[ast.AST, ...]

type FactDetail = (
    ElseBranch
    | WhileTrue
    | BreakInLoop
    | ReturnInLoop
    | MatchStatement
    | DelStatement
    | TryBlock
    | ExceptionBaseHandler
    | RaiseWithoutCause
    | StaticMethod
    | ClassMethod
    | PrivateClass
    | DataclassDecorator
    | ProtocolClass
    | RuntimeCheckable
    | AbcBase
    | HandwrittenInit
    | PostInit
    | ClassVarAnnotation
    | OperatorOverload
    | FunctionShape
    | MutableDefault
    | MutableModuleGlobal
    | GlobalStatement
    | ModuleLevelCall
    | SysPathMutation
    | OsEnviron
    | LambdaInCollection
    | InlineAnnotated
    | FutureAnnotations
    | AnyAnnotation
    | TypeAliasAnnotation
    | Comment
    | Docstring
    | AsyncioGather
    | AsyncioToThread
)


class Fact(BaseModel, frozen=True):
    line: int
    symbol: str | None
    detail: FactDetail


class ModuleFacts(BaseModel, frozen=True):
    path: str
    line_count: int
    facts: tuple[Fact, ...]

    @computed_field
    @property
    def counts(self) -> dict[str, int]:
        tally = Counter(fact.detail.kind for fact in self.facts)
        return dict(sorted(tally.items()))


class FactsReport(BaseModel, frozen=True):
    modules: tuple[ModuleFacts, ...]
    unparsable: tuple[UnparsableSource, ...]


@runtime_checkable
class NodeDetector(Protocol):
    def detect(self, node: ast.AST, ancestors: AncestorChain) -> Iterator[Fact]: ...


@runtime_checkable
class FactCollector(Protocol):
    def collect(self, module: ParsedModule) -> Iterator[Fact]: ...
