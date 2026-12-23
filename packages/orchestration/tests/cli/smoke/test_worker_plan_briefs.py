from typing import TYPE_CHECKING

import pytest
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.testing.command_runs import ORDERED_PLAN, create_worker_plan_harness

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.testing.command_runs import WorkerPlanHarness


class TestBriefBatch:
    @pytest.fixture
    def contracted_run(self, tmp_path: Path) -> WorkerPlanHarness:
        harness = create_worker_plan_harness(tmp_path.joinpath('repo'))
        harness.write_plan(f'contract_file: docs/contract.md\n{ORDERED_PLAN}')
        return harness

    @pytest.fixture
    def deadlocked_run(self, tmp_path: Path) -> WorkerPlanHarness:
        harness = create_worker_plan_harness(tmp_path.joinpath('repo'))
        first_slice = '  - name: add-policy\n'
        waiting_slice = f'{first_slice}    after: [use-policy]\n'
        harness.write_plan(ORDERED_PLAN.replace(first_slice, waiting_slice))
        return harness

    def test_slices_that_wait_on_each_other_are_refused_with_no_brief(
        self, deadlocked_run: WorkerPlanHarness
    ) -> None:
        result = deadlocked_run.run_command('brief', 'add-policy', 'use-policy')
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert not result.output

    def test_two_slices_are_briefed_after_the_base_commit(
        self, contracted_run: WorkerPlanHarness
    ) -> None:
        result = contracted_run.run_command('brief', 'use-policy', 'add-policy')
        commit = contracted_run.sample.repository.head.target
        opening = f'Base commit: {commit}\n\n# add-policy\n\n'
        assert result.output.startswith(opening)

    def test_each_brief_names_the_contract_from_the_repository_root(
        self, contracted_run: WorkerPlanHarness
    ) -> None:
        result = contracted_run.run_command('brief', 'use-policy', 'add-policy')
        contract = contracted_run.root.resolve().joinpath('docs/contract.md')
        assert result.output.count(f'Contract file: {contract}.') == 2

    def test_an_unknown_name_prints_no_brief(self, contracted_run: WorkerPlanHarness) -> None:
        result = contracted_run.run_command('brief', 'add-policy', 'no-such-slice')
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert not result.output
