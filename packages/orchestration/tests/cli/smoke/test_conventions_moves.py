from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.testing.command_runs import ConventionsHarness
from worker_orchestration.testing.findings import (
    describe_module,
    move_files,
    move_stages,
    uncommitted_stages,
)

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from worker_orchestration.testing.findings import MoveStage

ALPHA = 'src/demo/alpha.py'
BETA = 'src/demo/beta.py'
GAMMA = 'src/demo/gamma.py'
DELTA = 'src/demo/delta.py'

type Judgment = tuple[int, str, str, str]


def create_judged_project(folder: Path, *paths: str) -> tuple[SampleRepository, ConventionsHarness]:
    sample = SampleRepository.create(folder.joinpath('repo'))
    names = {path: path.removeprefix('src/demo/').removesuffix('.py') for path in paths}
    files = {path: describe_module(name) for path, name in names.items()}
    sample.commit_files('initial import', files)
    project = ConventionsHarness(root=sample.root)
    project.run_command('scan')
    for number in range(1, len(paths) + 1):
        project.run_command('leave', str(number), f'--reason=reason {number}')

    return sample, project


def set_aside(number: int, path: str) -> Judgment:
    return (number, path, 'leave', f'reason {number}')


def read_judgments(project: ConventionsHarness) -> set[Judgment]:
    return {
        (item.number, item.path, item.verdict, item.reason)
        for item in project.read_record().findings
    }


def read_merge_line(project: ConventionsHarness) -> str:
    output = project.run_command('scan').output
    return next(line for line in output.splitlines() if line.startswith('Kept: '))


class TestRescanAfterMoves:
    def assert_followed(self, project: ConventionsHarness, *expected: Judgment) -> None:
        merged = read_merge_line(project)
        assert merged == f'Kept: {len(expected)}. Added: 0. Dropped: 0.'
        assert read_judgments(project) == set(expected)

    @given(stage=move_stages, edited=st.booleans())
    def test_a_moved_finding_keeps_its_number_and_reason(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage, edited: bool
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('one'), ALPHA)
        move_files(sample, {ALPHA: BETA}, stage)
        if edited:
            sample.write_files({BETA: f'{describe_module("alpha")}EXTRA = 1\n'})

        self.assert_followed(project, set_aside(1, BETA))

    @given(first=uncommitted_stages, second=uncommitted_stages)
    def test_a_file_moved_twice_without_a_commit_is_followed_both_times(
        self, tmp_path_factory: pytest.TempPathFactory, *, first: MoveStage, second: MoveStage
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('twice'), ALPHA)
        move_files(sample, {ALPHA: BETA}, first)
        self.assert_followed(project, set_aside(1, BETA))
        move_files(sample, {BETA: GAMMA}, second)
        self.assert_followed(project, set_aside(1, GAMMA))

    @given(stage=move_stages, scanned_between=st.booleans())
    def test_a_file_that_took_an_old_path_keeps_its_own_findings(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        *,
        stage: MoveStage,
        scanned_between: bool,
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('swap'), ALPHA, GAMMA)
        move_files(sample, {ALPHA: BETA}, stage)
        if scanned_between:
            project.run_command('scan')

        move_files(sample, {GAMMA: ALPHA}, stage)
        self.assert_followed(project, set_aside(1, BETA), set_aside(2, ALPHA))
        self.assert_followed(project, set_aside(1, BETA), set_aside(2, ALPHA))

    @given(there=move_stages, back=move_stages)
    def test_a_move_that_is_undone_is_followed_back(
        self, tmp_path_factory: pytest.TempPathFactory, *, there: MoveStage, back: MoveStage
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('undo'), ALPHA)
        move_files(sample, {ALPHA: BETA}, there)
        project.run_command('scan')
        move_files(sample, {BETA: ALPHA}, back)
        self.assert_followed(project, set_aside(1, ALPHA))

    @given(stage=uncommitted_stages)
    def test_a_move_committed_after_the_scan_stays_followed(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('commit'), ALPHA)
        move_files(sample, {ALPHA: BETA}, stage)
        project.run_command('scan')
        commit = sample.commit_files('keep the move', {})
        self.assert_followed(project, set_aside(1, BETA))
        record = project.read_record()
        assert record.commit == commit
        assert record.uncommitted_renames == {}

    @given(stage=move_stages)
    def test_the_findings_of_a_deleted_file_are_dropped(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('drop'), ALPHA, DELTA)
        sample.root.joinpath(ALPHA).unlink()
        if stage != 'left':
            sample.repository.index.remove(ALPHA)
            sample.repository.index.write()

        if stage == 'committed':
            sample.commit_files('delete a module', {})

        merged = read_merge_line(project)
        assert merged == 'Kept: 1. Added: 0. Dropped: 1.'
        assert read_judgments(project) == {set_aside(2, DELTA)}


class TestOtherCommandsAfterAMove:
    saving_commands = st.sampled_from((
        ('leave', '1', '--reason=later'),
        ('close', '1'),
        ('plan', '--pick=1'),
    ))

    @given(stage=move_stages, command=saving_commands)
    def test_a_saving_command_saves_the_new_path_and_head(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        *,
        stage: MoveStage,
        command: tuple[str, ...],
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('save'), ALPHA)
        move_files(sample, {ALPHA: BETA}, stage)
        project.run_command(*command)
        record = project.read_record()
        assert {item.path for item in record.findings} == {BETA}
        assert record.commit == str(sample.repository.head.target)

    @given(stage=move_stages)
    def test_report_shows_the_new_path_and_writes_nothing(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample, project = create_judged_project(tmp_path_factory.mktemp('report'), ALPHA)
        move_files(sample, {ALPHA: BETA}, stage)
        saved = project.record_path.read_bytes()
        result = project.run_command('report')
        assert BETA in result.output
        assert ALPHA not in result.output
        assert project.record_path.read_bytes() == saved

    @given(stage=move_stages)
    def test_a_move_is_no_fix_and_a_fix_after_it_is(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample = SampleRepository.create(tmp_path_factory.mktemp('verify').joinpath('repo'))
        sample.commit_files('initial import', {ALPHA: describe_module('alpha')})
        project = ConventionsHarness(root=sample.root)
        project.run_command('scan')
        project.run_command('plan', '--pick', 'all')
        move_files(sample, {ALPHA: BETA}, stage)
        moved = project.run_command('verify')
        after_move = read_judgments(project)
        fixed = describe_module('alpha').replace('parts[len(parts) - 1]', 'parts[-1]')
        sample.write_files({BETA: fixed})
        repaired = project.run_command('verify')
        assert 'Fixed: 0.' in moved.output
        assert after_move == {(1, BETA, 'open', '')}
        assert 'Fixed: 1.' in repaired.output
        assert read_judgments(project) == {(1, BETA, 'fixed', '')}
