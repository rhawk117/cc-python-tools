"""The Protocols the idiom services accept: an example matcher and a report writer."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Sequence

    from python_idioms.schemas.reports import FindingReport


@runtime_checkable
class ExampleMatcher(Protocol):
    def matches_example(self, example: str) -> bool: ...


@runtime_checkable
class ReportWriter(Protocol):
    def render_report(self, report: FindingReport) -> str: ...

    def render_reports(self, reports: Sequence[FindingReport]) -> str: ...
