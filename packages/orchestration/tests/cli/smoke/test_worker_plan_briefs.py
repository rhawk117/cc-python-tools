from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.testing.command_runs import (
    ORDERED_PLAN,
    ConventionsHarness,
    create_worker_plan_harness,
)
from worker_orchestration.testing.findings import move_files, move_stages

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.testing.command_runs import WorkerPlanHarness
    from worker_orchestration.testing.findings import MoveStage

FIXED_HEADING = 'Already fixed in these files, keep them fixed'


def create_closed_run(folder: Path) -> WorkerPlanHarness:
    harness = create_worker_plan_harness(folder.joinpath('repo'))
    harness.write_plan(ORDERED_PLAN)
    conventions = ConventionsHarness(root=harness.root)
    conventions.run_command('scan')
    conventions.add_finding('--source', 'review')
    location = ('--path', 'src/demo/urls.py', '--line', '1', '--source', 'review')
    conventions.run_command('add', *location, '--rule', 'naming', '--message', 'still open')
    conventions.run_command('close', '1')
    return harness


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
        assert 'in a cycle: add-policy, use-policy' in result.error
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


class TestBriefFixedFindings:
    broken_records = st.binary(max_size=40).map(b'!'.__add__)

    @pytest.fixture
    def closed_run(self, tmp_path: Path) -> WorkerPlanHarness:
        return create_closed_run(tmp_path)

    @pytest.fixture
    def unscanned_run(self, tmp_path: Path) -> WorkerPlanHarness:
        harness = create_worker_plan_harness(tmp_path.joinpath('repo'))
        harness.write_plan(ORDERED_PLAN)
        return harness

    def test_a_brief_lists_what_was_closed_and_nothing_still_open(
        self, closed_run: WorkerPlanHarness
    ) -> None:
        result = closed_run.run_command('brief', 'use-policy')
        section = f'\n\n{FIXED_HEADING}:\n- src/demo/urls.py feature-envy: judged\n\n'
        assert section in result.output
        assert 'still open' not in result.output

    @given(stage=move_stages)
    def test_the_list_follows_a_renamed_file_without_writing_the_record(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        harness = create_closed_run(tmp_path_factory.mktemp('brief'))
        move_files(harness.sample, {'src/demo/urls.py': 'src/demo/links.py'}, stage)
        harness.write_plan(ORDERED_PLAN.replace('src/demo/urls.py', 'src/demo/links.py'))
        record_path = ConventionsHarness(root=harness.root).record_path
        saved = record_path.read_bytes()
        result = harness.run_command('brief', 'use-policy')
        assert f'{FIXED_HEADING}:\n- src/demo/links.py feature-envy: judged' in result.output
        assert record_path.read_bytes() == saved

    def test_without_a_record_a_brief_has_no_such_part(
        self, unscanned_run: WorkerPlanHarness
    ) -> None:
        result = unscanned_run.run_command('brief', 'use-policy')
        assert result.exit_code == ExitCode.CLEAN
        assert FIXED_HEADING not in result.output

    @given(content=broken_records)
    @example(content=b'').via('empty file')
    @example(content=b'{}').via('missing fields')
    def test_an_unreadable_record_is_refused_with_no_brief(
        self, tmp_path_factory: pytest.TempPathFactory, *, content: bytes
    ) -> None:
        harness = create_worker_plan_harness(tmp_path_factory.mktemp('broken').joinpath('repo'))
        harness.write_plan(ORDERED_PLAN)
        ConventionsHarness(root=harness.root).record_path.write_bytes(content)
        result = harness.run_command('brief', 'use-policy')
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert 'findings.json is not valid' in result.error
        assert not result.output
