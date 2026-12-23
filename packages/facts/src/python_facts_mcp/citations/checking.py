"""Checking that each cited file, line range and quote in a text exists inside the project."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from python_agent_tools_core.core.exception import PathOutsideProjectError
from python_facts_mcp.citations.domain import (
    CitationDocumentMissingError,
    CitationDocumentUnreadableError,
    CitationFailure,
    CitationOptions,
    CitationReport,
)
from python_facts_mcp.citations.markdown import find_uncited_rows, parse_citations
from python_facts_mcp.core.exception import DocumentChoiceError
from python_facts_mcp.parsing.sources import SourceFile, display_path, read_source

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from python_agent_tools_core.services.project_root import ProjectRoot
    from python_facts_mcp.citations.domain import Citation, CitationProblem

INLINE_DOCUMENT_NAME = '<text>'


def collapse_whitespace(text: str) -> str:
    return ' '.join(text.split())


def quote_matches(quote: str, lines: tuple[str, ...]) -> bool:
    return collapse_whitespace(quote) in collapse_whitespace(' '.join(lines))


@dataclass(slots=True, kw_only=True, frozen=True)
class CitationPolicy:
    citation: Citation
    source: SourceFile
    options: CitationOptions = field(default_factory=CitationOptions)

    @property
    def has_cited_range(self) -> bool:
        return 1 <= self.citation.start <= self.citation.end <= self.source.line_count

    @property
    def has_quote(self) -> bool:
        quote = collapse_whitespace(self.citation.quote or '')
        return len(quote) >= self.options.minimum_quote_characters

    @property
    def holds_quote(self) -> bool:
        cited = self.source.line_range(self.citation.start, self.citation.end)
        return quote_matches(self.citation.quote or '', cited)

    def get_citation_problem(self) -> CitationProblem | None:
        if not self.has_cited_range:
            return 'line_out_of_range'

        if not self.has_quote:
            return 'missing_quote'

        if not self.holds_quote:
            return 'quote_not_found'

        return None


@runtime_checkable
class SourceReader(Protocol):
    def read(self, root: ProjectRoot, path: Path) -> SourceFile: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class EncodedSourceReader:
    def read(self, root: ProjectRoot, path: Path) -> SourceFile:
        return read_source(root, path)


def create_source_reader() -> SourceReader:
    return EncodedSourceReader()


@dataclass(slots=True, kw_only=True, frozen=True)
class CitationChecker:
    root: ProjectRoot
    options: CitationOptions = field(default_factory=CitationOptions)
    source_reader: SourceReader = field(default_factory=create_source_reader)

    def read_cited_source(self, citation: Citation) -> SourceFile | CitationProblem:
        try:
            path = self.root.resolve(citation.path)
        except PathOutsideProjectError:
            return 'outside_workspace'

        if not path.is_file():
            return 'missing_file'

        try:
            return self.source_reader.read(self.root, path)
        except OSError, LookupError, SyntaxError, UnicodeError:
            return 'unreadable_file'

    def check_citation(self, citation: Citation) -> CitationProblem | None:
        source = self.read_cited_source(citation)
        if not isinstance(source, SourceFile):
            return source

        policy = CitationPolicy(citation=citation, source=source, options=self.options)
        return policy.get_citation_problem()

    def find_failures(self, citations: tuple[Citation, ...]) -> Iterator[CitationFailure]:
        for citation in citations:
            if problem := self.check_citation(citation):
                yield CitationFailure(citation=citation, problem=problem)

    def check_text(self, text: str, document: str) -> CitationReport:
        citations = parse_citations(text)
        return CitationReport(
            document=document,
            checked=len(citations),
            failures=tuple(self.find_failures(citations)),
            uncited_rows=find_uncited_rows(text),
        )

    def check_document(self, requested: str) -> CitationReport:
        path = self.root.resolve(requested)
        if not path.is_file():
            raise CitationDocumentMissingError(path=requested)

        document = display_path(self.root, path)
        try:
            text = path.read_text(encoding='utf-8')
        except (OSError, UnicodeError) as error:
            raise CitationDocumentUnreadableError(document=document, reason=str(error)) from error

        return self.check_text(text, document)


def get_document_choice_problem(path: str, text: str) -> DocumentChoiceError | None:
    if bool(path) == bool(text):
        return DocumentChoiceError()

    return None


def check_document_or_text(root: ProjectRoot, path: str, text: str) -> CitationReport:
    checker = CitationChecker(root=root)
    if path:
        return checker.check_document(path)

    return checker.check_text(text, INLINE_DOCUMENT_NAME)
