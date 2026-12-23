"""The match every matcher reports.

A matcher is configured by its rule entry. The few that also read .property-tests.yaml
live in matchers/project.py, and the catalog folds the project's settings into them alone.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    import ast


@dataclass(slots=True, kw_only=True, frozen=True)
class Match:
    line: int
    column: int
    detail: str = ''

    @classmethod
    def at(cls, node: ast.stmt | ast.expr, detail: str = '') -> Self:
        return cls(line=node.lineno, column=node.col_offset + 1, detail=detail)

    @classmethod
    def on_module(cls, detail: str = '') -> Self:
        return cls(line=1, column=1, detail=detail)
