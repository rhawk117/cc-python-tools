"""The finding report and the formats it can be printed in.

Lines and columns are 1-based; end_column points one past the last character.
"""

from typing import Literal

import msgspec

from python_idioms.schemas.domain import Category
from python_idioms.schemas.rules import Severity

type ReportFormat = Literal['text', 'json', 'markdown']


class FindingReport(msgspec.Struct, frozen=True, kw_only=True):
    path: str
    line: int
    column: int
    end_line: int
    end_column: int
    rule: str
    category: Category | Literal['syntax']
    severity: Severity
    intent: str
    matched: str
    write: str
    docs: str

    @property
    def location(self) -> str:
        return f'{self.path}:{self.line}:{self.column}'
