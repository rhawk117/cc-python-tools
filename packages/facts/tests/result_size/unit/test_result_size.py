"""The size limit: options, token estimates, the envelope and the step-down ladder."""

import json
from dataclasses import dataclass, field
from functools import partial
from itertools import count
from typing import TYPE_CHECKING, Any

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel
from python_facts_mcp.core.exception import (
    BudgetExceededError,
    InvalidBudgetError,
    UnstableTokenEstimateError,
)
from python_facts_mcp.schemas.result_size import (
    DEFAULT_BUDGET,
    MINIMUM_BUDGET,
    Detail,
    DetailView,
    OutputOptions,
)
from python_facts_mcp.services import result_size
from python_facts_mcp.services.result_size import estimate_tokens, render_sized_document

if TYPE_CHECKING:
    from collections.abc import Iterator

    from pydantic import JsonValue

FITS = 10
TOO_LARGE = 5000


class Text(BaseModel, frozen=True):
    value: str


@dataclass(slots=True, kw_only=True, frozen=True)
class SizedViews:
    full: int = FITS
    summary: int = FITS
    counts: int = 1
    summary_truncated: bool = False
    tried: list[Detail] = field(default_factory=list)

    def build(self, detail: Detail, size: int) -> DetailView:
        self.tried.append(detail)
        truncated = detail is Detail.SUMMARY and self.summary_truncated
        return DetailView(result=Text(value='x' * size), truncated=truncated)

    def build_full_view(self) -> DetailView:
        return self.build(Detail.FULL, self.full)

    def build_summary_view(self) -> DetailView:
        return self.build(Detail.SUMMARY, self.summary)

    def build_counts_view(self) -> DetailView:
        return self.build(Detail.COUNTS, self.counts)


@dataclass(slots=True, kw_only=True, frozen=True)
class LadderCase:
    requested: Detail
    sizes: tuple[int, int]
    returned: Detail


@dataclass(slots=True, kw_only=True, frozen=True)
class EstimateCase:
    text: str
    tokens: int


@dataclass(slots=True, kw_only=True, frozen=True)
class RisingEstimator:
    estimates: Iterator[int] = field(default_factory=partial(count, 1))

    def estimate_tokens(self, _text: str) -> int:
        return next(self.estimates)


def render_document(views: SizedViews, options: OutputOptions) -> dict[str, Any]:
    return json.loads(render_sized_document(views, options))


def pick_level(document: dict[str, Any]) -> dict[str, Any]:
    return {key: document[key] for key in ('detail', 'degraded', 'truncated')}


class TestEstimateTokens:
    cases = st.sampled_from((
        EstimateCase(text='name!', tokens=2),
        EstimateCase(text='one two', tokens=2),
        EstimateCase(text='abcdefghij', tokens=3),
        EstimateCase(text='a_b.c', tokens=3),
        EstimateCase(text='', tokens=0),
    ))

    @given(case=cases)
    def test_estimate_is_the_larger_of_units_and_quarter_length(
        self, *, case: EstimateCase
    ) -> None:
        assert estimate_tokens(case.text) == case.tokens


class TestOutputOptions:
    budgets_under_minimum = st.integers(max_value=MINIMUM_BUDGET - 1)

    def test_defaults_are_a_summary_within_the_default_budget(self) -> None:
        options = OutputOptions()

        assert {options.detail: options.budget} == {Detail.SUMMARY: DEFAULT_BUDGET}

    @given(budget=budgets_under_minimum)
    def test_budget_under_the_minimum_is_refused(self, *, budget: int) -> None:
        options = OutputOptions(budget=budget)

        with pytest.raises(InvalidBudgetError, match=f'at least {MINIMUM_BUDGET} tokens'):
            render_sized_document(SizedViews(), options)


class TestRenderSizedDocument:
    sizes = st.integers(min_value=0, max_value=600)
    ladder_cases = st.sampled_from((
        LadderCase(requested=Detail.FULL, sizes=(FITS, FITS), returned=Detail.FULL),
        LadderCase(requested=Detail.FULL, sizes=(TOO_LARGE, FITS), returned=Detail.SUMMARY),
        LadderCase(requested=Detail.FULL, sizes=(TOO_LARGE, TOO_LARGE), returned=Detail.COUNTS),
        LadderCase(requested=Detail.SUMMARY, sizes=(FITS, TOO_LARGE), returned=Detail.COUNTS),
    ))

    @given(case=ladder_cases)
    def test_step_down_names_the_level_and_marks_it_degraded(self, *, case: LadderCase) -> None:
        full, summary = case.sizes
        options = OutputOptions(detail=case.requested, budget=MINIMUM_BUDGET)

        document = render_document(SizedViews(full=full, summary=summary), options)

        stepped_down = case.returned != case.requested
        assert pick_level(document) == {
            'detail': case.returned,
            'degraded': stepped_down,
            'truncated': stepped_down,
        }

    @given(size=sizes)
    def test_tokens_count_the_whole_document_and_stay_in_budget(self, *, size: int) -> None:
        options = OutputOptions(detail=Detail.FULL, budget=MINIMUM_BUDGET)

        text = render_sized_document(SizedViews(full=size, summary=size), options)

        tokens = json.loads(text)['tokens']
        assert tokens == estimate_tokens(text)
        assert tokens <= MINIMUM_BUDGET

    def test_envelope_carries_the_result_and_the_workspace(self) -> None:
        workspace: JsonValue = {'source_roots': ['src']}
        options = OutputOptions(budget=MINIMUM_BUDGET, workspace=workspace)

        text = render_sized_document(SizedViews(summary=3), options)

        assert json.loads(text) == {
            'detail': 'summary',
            'budget': MINIMUM_BUDGET,
            'tokens': estimate_tokens(text),
            'truncated': False,
            'degraded': False,
            'result': {'value': 'xxx'},
            'workspace': workspace,
        }

    def test_a_truncated_view_marks_the_document_truncated(self) -> None:
        document = render_document(SizedViews(summary_truncated=True), OutputOptions())

        assert pick_level(document) == {'detail': 'summary', 'degraded': False, 'truncated': True}

    def test_only_the_tried_levels_are_built(self) -> None:
        views = SizedViews()

        render_sized_document(views, OutputOptions())

        assert set(views.tried) == {Detail.SUMMARY}

    def test_counts_over_the_budget_is_refused(self) -> None:
        options = OutputOptions(detail=Detail.COUNTS, budget=MINIMUM_BUDGET)

        with pytest.raises(BudgetExceededError, match=f'within {MINIMUM_BUDGET} tokens'):
            render_sized_document(SizedViews(counts=TOO_LARGE), options)

    @pytest.fixture
    def unsettled_estimate(self, monkeypatch: pytest.MonkeyPatch) -> None:
        estimator = RisingEstimator()
        monkeypatch.setattr(result_size, 'estimate_tokens', estimator.estimate_tokens)

    @pytest.mark.usefixtures('unsettled_estimate')
    def test_estimate_that_never_settles_is_refused(self) -> None:
        with pytest.raises(UnstableTokenEstimateError, match='did not stabilize'):
            render_sized_document(SizedViews(), OutputOptions())
