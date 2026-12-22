"""The full, summary and counts views of a facts report."""

from collections import Counter
from dataclasses import dataclass, field
from heapq import nsmallest
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel
from python_facts_mcp.result_size import DetailView, SummaryLimits

if TYPE_CHECKING:
    from python_facts_mcp.facts.report import FactsReport, ModuleFacts


class CountsView(BaseModel, frozen=True):
    modules: int
    lines: int
    facts: int
    fact_kinds: dict[str, int]
    unparsable: int


class SummaryModule(BaseModel, frozen=True):
    path: str
    lines: int
    facts: int


class Narrowing(BaseModel, frozen=True):
    paths: tuple[str, ...]
    detail: Literal['full'] = 'full'
    with_function_shapes: bool


class SummaryView(BaseModel, frozen=True):
    counts: CountsView
    modules: tuple[SummaryModule, ...]
    narrowing: Narrowing


def count_facts(report: FactsReport) -> CountsView:
    modules = report.modules
    fact_kinds = Counter(fact.detail.kind for module in modules for fact in module.facts)
    return CountsView(
        modules=len(modules),
        lines=sum(module.line_count for module in modules),
        facts=fact_kinds.total(),
        fact_kinds=dict(sorted(fact_kinds.items())),
        unparsable=len(report.unparsable),
    )


def rank_module(module: ModuleFacts) -> tuple[int, int, str]:
    return (-len(module.facts), -module.line_count, module.path)


def summarize_module(module: ModuleFacts) -> SummaryModule:
    return SummaryModule(path=module.path, lines=module.line_count, facts=len(module.facts))


@dataclass(slots=True, kw_only=True, frozen=True)
class FactsViews:
    report: FactsReport
    narrowing: Narrowing
    limits: SummaryLimits = field(default_factory=SummaryLimits)

    def build_full_view(self) -> DetailView:
        return DetailView(result=self.report)

    def build_summary_view(self) -> DetailView:
        ranked = nsmallest(self.limits.modules, self.report.modules, key=rank_module)
        summary = SummaryView(
            counts=count_facts(self.report),
            modules=tuple(map(summarize_module, ranked)),
            narrowing=self.narrowing,
        )
        omitted = len(self.report.modules) > self.limits.modules
        return DetailView(result=summary, truncated=omitted)

    def build_counts_view(self) -> DetailView:
        return DetailView(result=count_facts(self.report))
