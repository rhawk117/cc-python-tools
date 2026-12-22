"""The records of a call map report and its full, summary and counts views."""

from collections import Counter
from dataclasses import dataclass
from operator import not_
from typing import Literal, get_args

from pydantic import BaseModel, Field, computed_field
from python_facts_mcp.calls.domain import Reference, ReferenceContext, SymbolKind
from python_facts_mcp.parsing.sources import UnparsableSource
from python_facts_mcp.result_size import DetailView

type ContextCounts = dict[ReferenceContext, int]


def count_contexts(references: tuple[Reference, ...]) -> ContextCounts:
    counted = Counter(item.context for item in references)
    contexts = get_args(ReferenceContext.__value__)
    return {context: counted[context] for context in contexts if context in counted}


def list_referencing_paths(
    references: tuple[Reference, ...], defining_path: str
) -> tuple[str, ...]:
    return tuple(sorted({item.path for item in references} - {defining_path}))


class SymbolDefinitionRecord(BaseModel, frozen=True):
    module: str
    path: str
    name: str
    kind: SymbolKind
    line: int

    @computed_field
    @property
    def is_public(self) -> bool:
        return not self.name.startswith('_')


class SymbolUsageRecord(BaseModel, frozen=True):
    definition: SymbolDefinitionRecord
    references: tuple[Reference, ...]

    @computed_field
    @property
    def reference_count(self) -> int:
        return len(self.references)

    @computed_field
    @property
    def referencing_paths(self) -> tuple[str, ...]:
        return list_referencing_paths(self.references, self.definition.path)

    @computed_field
    @property
    def context_counts(self) -> ContextCounts:
        return count_contexts(self.references)


class SymbolSummary(BaseModel, frozen=True):
    name: str
    kind: SymbolKind
    line: int
    referencing_paths: tuple[str, ...]
    context_counts: ContextCounts


class ModuleMetrics(BaseModel, frozen=True):
    path: str
    module: str
    fan_in: int
    fan_out: int
    public_symbols: int
    private_symbols: int
    function_count: int
    max_function_statements: int
    max_parameters: int
    test_paths: tuple[str, ...]

    @computed_field
    @property
    def instability(self) -> float | None:
        coupling = self.fan_in + self.fan_out
        if coupling == 0:
            return None

        return self.fan_out / coupling


class ModuleCalls(BaseModel, frozen=True):
    metrics: ModuleMetrics
    external: tuple[SymbolSummary, ...]
    internal_only: tuple[str, ...]
    unreferenced: tuple[str, ...]


class LeftOutModule(BaseModel, frozen=True):
    path: str
    module: str
    kept_path: str
    reason: str = 'another module has the same name'


class CallsReport(BaseModel, frozen=True):
    modules: tuple[ModuleCalls, ...]
    unparsable: tuple[UnparsableSource, ...]
    left_out: tuple[LeftOutModule, ...] = Field(default=(), exclude_if=not_)


class SymbolReferencesReport(BaseModel, frozen=True):
    name: str
    symbols: tuple[SymbolUsageRecord, ...]
    unparsable: tuple[UnparsableSource, ...]
    left_out: tuple[LeftOutModule, ...] = Field(default=(), exclude_if=not_)
    defined_in_left_out: tuple[str, ...] = Field(default=(), exclude_if=not_)


class SymbolCategoryCounts(BaseModel, frozen=True):
    external: int
    internal_only: int
    unreferenced: int


class CallsCounts(BaseModel, frozen=True):
    modules: int
    symbol_categories: SymbolCategoryCounts
    unparsable: int
    left_out: int = Field(default=0, exclude_if=not_)


class ReferencesCounts(BaseModel, frozen=True):
    symbols: int
    references: int
    unparsable: int
    left_out: int = Field(default=0, exclude_if=not_)
    defined_in_left_out: int = Field(default=0, exclude_if=not_)


class RankedModule(BaseModel, frozen=True):
    path: str
    fan_in: int
    fan_out: int
    max_function_statements: int


class RankedSymbol(BaseModel, frozen=True):
    path: str
    name: str
    kind: SymbolKind
    references: int


class Narrowing(BaseModel, frozen=True):
    paths: tuple[str, ...]
    symbol: str | None
    detail: Literal['full'] = 'full'


class CallsSummary(BaseModel, frozen=True):
    counts: CallsCounts
    modules: tuple[RankedModule, ...]
    top_referenced_symbols: tuple[RankedSymbol, ...]
    narrowing: Narrowing
    left_out: tuple[LeftOutModule, ...] = Field(default=(), exclude_if=not_)


class ReferencesSummary(BaseModel, frozen=True):
    counts: ReferencesCounts
    top_referenced_symbols: tuple[RankedSymbol, ...]
    narrowing: Narrowing
    left_out: tuple[LeftOutModule, ...] = Field(default=(), exclude_if=not_)
    defined_in_left_out: tuple[str, ...] = Field(default=(), exclude_if=not_)


@dataclass(slots=True, kw_only=True, frozen=True)
class CallMapViews:
    report: CallsReport | SymbolReferencesReport
    summary: CallsSummary | ReferencesSummary
    counts: CallsCounts | ReferencesCounts
    truncated: bool

    def build_full_view(self) -> DetailView:
        return DetailView(result=self.report)

    def build_summary_view(self) -> DetailView:
        return DetailView(result=self.summary, truncated=self.truncated)

    def build_counts_view(self) -> DetailView:
        return DetailView(result=self.counts)
