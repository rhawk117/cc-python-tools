from typing import TYPE_CHECKING

import pytest
from test_harness.adapters.runner import PytestRunner
from test_harness.schemas.config import SuitePaths
from test_harness.services.value.campaign import MutationCampaign
from test_harness.services.value.replay import HistoryReplay
from test_harness.services.value.report import CampaignReport
from test_harness.testing.repositories import SampleRepository

if TYPE_CHECKING:
    from pathlib import Path

    from test_harness.schemas.config import MutationSettings
    from test_harness.services.value.replay import ReplayResult
    from test_harness.services.value.report import CampaignSummary


@pytest.fixture
def history(tmp_path: Path) -> SampleRepository:
    tests = (
        'from lib import at_most\n\n\n'
        'def test_equal_values_are_within_bound() -> None:\n'
        '    assert at_most(2, 2)\n\n\n'
        'def test_larger_value_is_outside_bound() -> None:\n'
        '    assert not at_most(3, 2)\n'
    )
    total = 'def total(prices):\n    return {}\n'
    exclusive = 'def at_most(a, b):\n    return a < b\n\n\n'
    inclusive = 'def at_most(a, b):\n    return a <= b\n\n\n'
    repository = SampleRepository.create(tmp_path.joinpath('project'))
    repository.commit_files(
        'initial import',
        {
            'pyproject.toml': '[tool.pytest]\npythonpath = ["."]\n',
            'tests/test_lib.py': tests,
            'lib.py': exclusive + total.format(0),
        },
    )
    repository.commit_files('fix: inclusive bound', {'lib.py': inclusive + total.format(0)})
    repository.commit_files(
        'fix: total sums prices', {'lib.py': inclusive + total.format('sum(prices)')}
    )
    return repository


class TestHistoryReplay:
    @pytest.fixture
    def replayed(
        self, history: SampleRepository, interpreter_pytest: MutationSettings
    ) -> list[ReplayResult]:
        replay = HistoryReplay(
            repository=history.git,
            suite_paths=SuitePaths(),
            settings=interpreter_pytest,
            tests=('tests',),
        )
        return replay.replay_commits(history.git.find_fix_commits('^fix', limit=5))

    def test_covered_fix_is_caught_and_uncovered_fix_is_missed(
        self, replayed: list[ReplayResult]
    ) -> None:
        verdicts = {result.commit.subject: result.status for result in replayed}
        assert verdicts == {
            'fix: inclusive bound': 'caught',
            'fix: total sums prices': 'missed',
        }


class TestMutationCampaign:
    @pytest.fixture
    def summary(
        self, history: SampleRepository, interpreter_pytest: MutationSettings
    ) -> CampaignSummary:
        with history.git.scratch_worktree(carry_working_changes=True) as worktree:
            campaign = MutationCampaign(
                runner=PytestRunner(root=worktree.root, settings=interpreter_pytest),
                target=worktree.root.joinpath('lib.py'),
                tests=('tests',),
            )
            baseline = campaign.run_baseline()
            results = list(campaign.iter_results(campaign.iter_mutants(None)))
        return CampaignReport(results=results, tests=baseline.passed).summarize()

    def test_kills_are_credited_to_the_test_that_failed(self, summary: CampaignSummary) -> None:
        credited = {item.test for item in summary.tests if item.kills}
        assert credited == {'tests.test_lib::test_equal_values_are_within_bound'}

    def test_uncovered_code_survives(self, summary: CampaignSummary) -> None:
        assert 'line 6: return value -> return None' in summary.survivors
