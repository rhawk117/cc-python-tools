import ast
from collections import Counter
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from test_harness.services.value.campaign import MutantResult
from test_harness.services.value.mutation import Mutant, Replacement
from test_harness.services.value.report import CampaignReport

if TYPE_CHECKING:
    from hypothesis.strategies import SearchStrategy


@st.composite
def mutant_results(draw: st.DrawFn, test_names: SearchStrategy[str]) -> MutantResult:
    line = draw(st.integers(min_value=1, max_value=200), label='line')
    mutant = Mutant(
        node_index=line,
        line=line,
        kind='comparison',
        replacement=Replacement(field_name='ops', value=[ast.Lt()], description='LtE -> Lt'),
        source='',
    )
    return MutantResult(
        mutant=mutant,
        killed_by=draw(st.frozensets(test_names), label='killed by'),
        timed_out=draw(st.booleans(), label='timed out'),
    )


class TestCampaignReport:
    test_names = st.sampled_from(('t::a', 't::b', 't::c', 't::d'))
    reports = st.builds(
        CampaignReport,
        results=st.lists(mutant_results(test_names), max_size=20),
        tests=st.frozensets(test_names),
    )

    @given(report=reports)
    def test_every_mutant_is_killed_or_survives(self, *, report: CampaignReport) -> None:
        summary = report.summarize()
        assert summary.killed + len(summary.survivors) == summary.mutants

    @given(report=reports)
    def test_unique_kills_never_exceed_kills(self, *, report: CampaignReport) -> None:
        inflated = {
            item.test for item in report.summarize().tests if item.unique_kills > item.kills
        }
        assert not inflated

    @given(report=reports)
    def test_unique_kills_count_sole_killers(self, *, report: CampaignReport) -> None:
        sole_killers = (result.killed_by for result in report.results if len(result.killed_by) == 1)
        expected = Counter(test for killers in sole_killers for test in killers)
        actual = Counter({item.test: item.unique_kills for item in report.summarize().tests})
        assert actual == expected

    @given(report=reports)
    def test_every_selected_test_is_listed(self, *, report: CampaignReport) -> None:
        listed = {item.test for item in report.summarize().tests}
        assert report.tests <= listed

    @given(report=reports)
    def test_every_mutant_lists_the_tests_that_killed_it(self, *, report: CampaignReport) -> None:
        listed = Counter(
            (outcome.label, frozenset(outcome.killed_by)) for outcome in report.summarize().outcomes
        )
        expected = Counter((result.mutant.label, result.killed_by) for result in report.results)
        assert listed == expected
