"""Finding reports and the writers that print them as text, JSON or Markdown.

Lines and columns are 1-based; end_column points one past the last character. The
JSON writer prints one array, empty when nothing was found, so an agent can always
decode the output whole.
"""

from enum import StrEnum, auto
from itertools import groupby
from operator import attrgetter
from typing import TYPE_CHECKING, Protocol, runtime_checkable

import msgspec
import msgspec.json

from python_idioms.markdown import DOCUMENT_RENDERER
from python_idioms.rules import Severity

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


class ReportFormat(StrEnum):
    TEXT = auto()
    JSON = auto()
    MARKDOWN = auto()


class FindingReport(msgspec.Struct, frozen=True, kw_only=True):
    path: str
    line: int
    column: int
    end_line: int
    end_column: int
    rule: str
    category: str
    severity: Severity
    intent: str
    matched: str
    write: str
    docs: str

    @property
    def location(self) -> str:
        return f'{self.path}:{self.line}:{self.column}'


def create_syntax_error_report(source_path: Path, error: SyntaxError) -> FindingReport:
    line = error.lineno or 1
    column = error.offset or 1
    return FindingReport(
        path=str(source_path),
        line=line,
        column=column,
        end_line=error.end_lineno or line,
        end_column=error.end_offset or column,
        rule='syntax-error',
        category='syntax',
        severity='error',
        intent=error.msg,
        matched=error.text or '',
        write='',
        docs='https://docs.python.org/3/reference/grammar.html',
    )


@runtime_checkable
class ReportWriter(Protocol):
    def render_report(self, report: FindingReport) -> str: ...

    def render_reports(self, reports: Sequence[FindingReport]) -> str: ...


class TextReportWriter:
    def render_report(self, report: FindingReport) -> str:
        heading = f'{report.location}\t{report.rule}\t{report.intent}'
        return f'{heading}\n\twrite: {report.write}\n' if report.write else f'{heading}\n'

    def render_reports(self, reports: Sequence[FindingReport]) -> str:
        return ''.join(map(self.render_report, reports))


class JsonReportWriter:
    def render_report(self, report: FindingReport) -> str:
        return msgspec.json.encode(report).decode()

    def render_reports(self, reports: Sequence[FindingReport]) -> str:
        return msgspec.json.encode(reports).decode() + '\n'


class MarkdownReportWriter:
    def render_report(self, report: FindingReport) -> str:
        location = f'{report.line}:{report.column}'
        heading = DOCUMENT_RENDERER.render(t'### {location} {report.rule:code}')
        docs = f' ([docs]({report.docs}))' if report.docs else ''
        intent = DOCUMENT_RENDERER.render(t'{report.intent}{docs}')
        found = f'Found:\n\n```python\n{report.matched}\n```'
        write = f'Write:\n\n```python\n{report.write}\n```' if report.write else ''
        return '\n\n'.join(filter(None, [heading, intent, found, write]))

    def render_file_section(self, path: str, reports: Sequence[FindingReport]) -> str:
        sections = map(self.render_report, reports)
        return '\n\n'.join([DOCUMENT_RENDERER.render(t'## {path:code}'), *sections])

    def render_reports(self, reports: Sequence[FindingReport]) -> str:
        if not reports:
            return 'No findings.\n'

        file_groups = groupby(reports, key=attrgetter('path'))
        file_sections = (self.render_file_section(path, list(group)) for path, group in file_groups)
        return '\n\n'.join(file_sections) + '\n'


def create_report_writers() -> dict[ReportFormat, ReportWriter]:
    return {
        ReportFormat.TEXT: TextReportWriter(),
        ReportFormat.JSON: JsonReportWriter(),
        ReportFormat.MARKDOWN: MarkdownReportWriter(),
    }
