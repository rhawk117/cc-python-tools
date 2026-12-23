"""The full, summary and counts views of a call map report."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_facts_mcp.schemas.result_size import DetailView

if TYPE_CHECKING:
    from python_facts_mcp.schemas.call_views import (
        CallsCounts,
        CallsReport,
        CallsSummary,
        ReferencesCounts,
        ReferencesSummary,
        SymbolReferencesReport,
    )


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
