"""The records of the summary and counts views of a facts report."""

from typing import Literal

from pydantic import BaseModel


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
