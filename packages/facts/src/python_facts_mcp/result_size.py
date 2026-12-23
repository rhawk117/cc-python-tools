"""A JSON result kept within an estimated token budget by lowering its level of detail."""

import json
import math
import re
from dataclasses import dataclass, field
from enum import StrEnum, auto
from itertools import dropwhile
from typing import Protocol, runtime_checkable

from pydantic import BaseModel, JsonValue, SerializeAsAny
from python_agent_tools_core.core.exception import PythonAgentToolsError

DEFAULT_BUDGET = 4000
MINIMUM_BUDGET = 256
TOKEN_ESTIMATE_PASS_LIMIT = 32
LEXICAL_UNIT = re.compile(r'\w+|[^\w\s]')

AnyModel = SerializeAsAny[BaseModel]


class Detail(StrEnum):
    FULL = auto()
    SUMMARY = auto()
    COUNTS = auto()


class InvalidBudgetError(PythonAgentToolsError):
    def __init__(self, *, budget: int) -> None:
        self.budget = budget
        self.minimum = MINIMUM_BUDGET
        super().__init__(f'output budget must be at least {MINIMUM_BUDGET} tokens')


class BudgetExceededError(PythonAgentToolsError):
    def __init__(self, *, budget: int) -> None:
        self.budget = budget
        super().__init__(f'counts response does not fit within {budget} tokens')


class UnstableTokenEstimateError(PythonAgentToolsError):
    def __init__(self) -> None:
        super().__init__('output token estimate did not stabilize')


@dataclass(slots=True, kw_only=True, frozen=True)
class OutputOptions:
    detail: Detail = Detail.SUMMARY
    budget: int = DEFAULT_BUDGET
    workspace: JsonValue = field(default_factory=dict)


@dataclass(slots=True, kw_only=True, frozen=True)
class DetailView:
    result: BaseModel
    truncated: bool = False


@dataclass(slots=True, kw_only=True, frozen=True)
class SummaryLimits:
    modules: int = 20
    symbols: int = 20
    left_out: int = 20


@runtime_checkable
class DetailViews(Protocol):
    def build_full_view(self) -> DetailView: ...

    def build_summary_view(self) -> DetailView: ...

    def build_counts_view(self) -> DetailView: ...


class ResponseEnvelope(BaseModel, frozen=True):
    detail: Detail
    budget: int
    tokens: int
    truncated: bool
    degraded: bool
    result: AnyModel
    workspace: JsonValue


def estimate_tokens(text: str) -> int:
    lexical_units = sum(1 for _ in LEXICAL_UNIT.finditer(text))
    return max(lexical_units, math.ceil(len(text) / 4))


def build_view(views: DetailViews, detail: Detail) -> DetailView:
    builders = {
        Detail.FULL: views.build_full_view,
        Detail.SUMMARY: views.build_summary_view,
        Detail.COUNTS: views.build_counts_view,
    }
    return builders[detail]()


def serialize_envelope(envelope: ResponseEnvelope) -> str:
    return json.dumps(envelope.model_dump(mode='json'), separators=(',', ':'))


def render_envelope(envelope: ResponseEnvelope) -> str:
    candidate = envelope
    text = serialize_envelope(candidate)
    remaining = TOKEN_ESTIMATE_PASS_LIMIT - 1
    while remaining and (tokens := estimate_tokens(text)) != candidate.tokens:
        candidate = candidate.model_copy(update={'tokens': tokens})
        text = serialize_envelope(candidate)
        remaining -= 1

    if estimate_tokens(text) != candidate.tokens:
        raise UnstableTokenEstimateError

    return text


def render_level(views: DetailViews, detail: Detail, options: OutputOptions) -> str:
    view = build_view(views, detail)
    degraded = detail != options.detail
    envelope = ResponseEnvelope(
        detail=detail,
        budget=options.budget,
        tokens=0,
        truncated=view.truncated or degraded,
        degraded=degraded,
        result=view.result,
        workspace=options.workspace,
    )
    return render_envelope(envelope)


def get_budget_problem(options: OutputOptions) -> InvalidBudgetError | None:
    if options.budget < MINIMUM_BUDGET:
        return InvalidBudgetError(budget=options.budget)

    return None


def render_sized_document(views: DetailViews, options: OutputOptions) -> str:
    if problem := get_budget_problem(options):
        raise problem

    ladder = dropwhile(options.detail.__ne__, Detail)
    documents = (render_level(views, detail, options) for detail in ladder)
    fitting = (text for text in documents if estimate_tokens(text) <= options.budget)
    document = next(fitting, None)
    if document is None:
        raise BudgetExceededError(budget=options.budget)

    return document
