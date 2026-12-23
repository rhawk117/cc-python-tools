"""The records of Python sources: read, parsed or unreadable."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:
    import ast


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceFile:
    path: str
    text: str

    @property
    def lines(self) -> tuple[str, ...]:
        if not self.text:
            return ()
        return tuple(self.text.removesuffix('\n').split('\n'))

    @property
    def line_count(self) -> int:
        return len(self.lines)

    def line_range(self, start: int, end: int) -> tuple[str, ...]:
        return self.lines[start - 1 : end]


@dataclass(frozen=True, slots=True, kw_only=True)
class ParsedModule:
    source: SourceFile
    tree: ast.Module


@dataclass(frozen=True, slots=True, kw_only=True)
class UnreadableSource:
    path: str
    line: int | None
    reason: str


class UnparsableSource(BaseModel, frozen=True):
    path: str
    line: int | None
    message: str


type ParseOutcome = ParsedModule | UnreadableSource


@dataclass(frozen=True, slots=True, kw_only=True)
class LoadedSources:
    modules: tuple[ParsedModule, ...]
    unreadable: tuple[UnreadableSource, ...]

    @property
    def by_path(self) -> dict[str, ParseOutcome]:
        parsed: dict[str, ParseOutcome] = {module.source.path: module for module in self.modules}
        return parsed | {source.path: source for source in self.unreadable}
