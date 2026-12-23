"""Citations found in a text, the report of checking them and the check options."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, computed_field

type CitationProblem = Literal[
    'outside_workspace',
    'missing_file',
    'unreadable_file',
    'line_out_of_range',
    'missing_quote',
    'quote_not_found',
]


class Citation(BaseModel, frozen=True):
    document_line: int
    path: str
    start: int
    end: int
    quote: str | None


class CitationFailure(BaseModel, frozen=True):
    citation: Citation
    problem: CitationProblem


class CitationReport(BaseModel, frozen=True):
    document: str
    checked: int
    failures: tuple[CitationFailure, ...]
    uncited_rows: tuple[int, ...]

    @computed_field
    @property
    def passed(self) -> bool:
        return not self.failures and not self.uncited_rows


@dataclass(slots=True, kw_only=True, frozen=True)
class CitationOptions:
    minimum_quote_characters: int = 3
