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
