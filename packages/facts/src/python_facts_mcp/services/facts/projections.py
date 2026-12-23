"""The full, summary and counts views of a facts report."""

from collections import Counter
from dataclasses import dataclass, field
from heapq import nsmallest
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.fact_views import CountsView, SummaryModule, SummaryView
from python_facts_mcp.schemas.result_size import DetailView, SummaryLimits

if TYPE_CHECKING:
    from python_facts_mcp.schemas.fact_views import Narrowing
    from python_facts_mcp.schemas.facts import FactsReport, ModuleFacts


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
