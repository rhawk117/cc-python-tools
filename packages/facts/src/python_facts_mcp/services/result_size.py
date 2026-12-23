"""A JSON result kept within an estimated token budget by lowering its level of detail."""

import json
import math
import re
from itertools import dropwhile
from typing import TYPE_CHECKING

from python_facts_mcp.core.exception import (
    BudgetExceededError,
    InvalidBudgetError,
    UnstableTokenEstimateError,
)
from python_facts_mcp.schemas.result_size import (
    MINIMUM_BUDGET,
    Detail,
    ResponseEnvelope,
)

if TYPE_CHECKING:
    from python_facts_mcp.core.interfaces import DetailViews
    from python_facts_mcp.schemas.result_size import DetailView, OutputOptions

TOKEN_ESTIMATE_PASS_LIMIT = 32
LEXICAL_UNIT = re.compile(r'\w+|[^\w\s]')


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
        return InvalidBudgetError(budget=options.budget, minimum=MINIMUM_BUDGET)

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
