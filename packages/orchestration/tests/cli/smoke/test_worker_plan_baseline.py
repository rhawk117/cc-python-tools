import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from python_idioms.adapters.console import StandardIO
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.cli.worker_plan import main
from worker_orchestration.schemas.domain_types import ExitCode

if TYPE_CHECKING:
    from pathlib import Path

ORDERED_PLAN = """\
goal: Split the uploads module.
slices:
  - name: add-policy
    agent: pip-squeak
    files: [src/demo/policy.py]
    behavior: UploadPolicy reports oversized uploads.
    done_when: uv run pytest -q tests/unit/demo passes
  - name: use-policy
    agent: pip-squeak
    files: [src/demo/urls.py]
    behavior: take_last consults UploadPolicy.
    done_when: uv run pytest -q tests/unit/demo passes
    after: [add-policy]
"""
CONTENDED_PLAN = ORDERED_PLAN.replace('    after: [add-policy]\n', '').replace(
    'src/demo/policy.py', 'src/demo/urls.py'
)
DATA_PLAN = ORDERED_PLAN + 'behavior_commands: [cat data.txt]\n'
BUILD_KEYS = """\
conventions: project
check_commands: [uv run pytest -q]
stages: [build]
"""


@dataclass(slots=True, kw_only=True, frozen=True)
class PlanRun:
    sample: SampleRepository
    root: Path

    def write_plan(self, plan_text: str) -> None:
        plan_path = self.root.joinpath('.python-agent-tools', 'plan.yaml')
        plan_path.parent.mkdir(exist_ok=True)
        plan_path.write_text(plan_text, encoding='utf-8')

    def run_command(self, *arguments: str) -> tuple[int, str]:
        stdout = io.StringIO()
        std = StandardIO(stdout=stdout, stderr=stdout)
        exit_code = main([*arguments, '--root', str(self.root)], std=std)
        return exit_code, stdout.getvalue()


def create_run(folder: Path) -> PlanRun:
    sample = SampleRepository.create(folder)
    sample.commit_files('initial import', {'src/demo/urls.py': 'URLS = ()\n'})
    return PlanRun(sample=sample, root=sample.root)


@pytest.fixture
def plan_run(tmp_path: Path) -> PlanRun:
    return create_run(tmp_path.joinpath('repo'))


@pytest.fixture
def ordered_run(plan_run: PlanRun) -> PlanRun:
    plan_run.write_plan(ORDERED_PLAN)
    return plan_run


class TestCheck:
    @pytest.fixture
    def keyed_run(self, plan_run: PlanRun) -> PlanRun:
        plan_run.write_plan(BUILD_KEYS + ORDERED_PLAN)
        return plan_run

    @pytest.fixture
    def contended_run(self, plan_run: PlanRun) -> PlanRun:
        plan_run.write_plan(CONTENDED_PLAN)
        return plan_run

    @pytest.fixture
    def unknown_key_run(self, plan_run: PlanRun) -> PlanRun:
        plan_run.write_plan(ORDERED_PLAN.replace('goal:', 'goals:'))
        return plan_run

    def assert_check_exits(self, plan_run: PlanRun, expected: ExitCode) -> str:
        exit_code, output = plan_run.run_command('check')
        assert exit_code == expected
        return output

    def test_an_ordered_plan_runs_in_two_waves(self, ordered_run: PlanRun) -> None:
        output = self.assert_check_exits(ordered_run, ExitCode.CLEAN)
        assert 'Wave 2' in output

    def test_a_plan_without_the_build_keys_passes_with_warnings(self, ordered_run: PlanRun) -> None:
        output = self.assert_check_exits(ordered_run, ExitCode.CLEAN)
        warnings = [line for line in output.splitlines() if line.startswith('warning: ')]
        assert {line.split()[-2] for line in warnings} == {
            'conventions',
            'check_commands',
            'stages',
        }

    def test_a_plan_with_the_build_keys_gets_no_warning(self, keyed_run: PlanRun) -> None:
        output = self.assert_check_exits(keyed_run, ExitCode.CLEAN)
        assert 'warning:' not in output

    def test_a_plan_with_problems_still_gets_warnings(self, contended_run: PlanRun) -> None:
        output = self.assert_check_exits(contended_run, ExitCode.PROBLEMS)
        assert 'records no check commands' in output

    def test_contended_slices_are_problems(self, contended_run: PlanRun) -> None:
        output = self.assert_check_exits(contended_run, ExitCode.PROBLEMS)
        assert 'src/demo/urls.py' in output

    def test_an_unknown_key_cannot_run(self, unknown_key_run: PlanRun) -> None:
        self.assert_check_exits(unknown_key_run, ExitCode.CANNOT_RUN)


class TestBriefAndScope:
    @pytest.fixture
    def started_run(self, ordered_run: PlanRun) -> PlanRun:
        ordered_run.run_command('start')
        return ordered_run

    @pytest.fixture
    def changed_inside_run(self, started_run: PlanRun) -> PlanRun:
        started_run.sample.write_files({'src/demo/urls.py': 'URLS = ("a",)\n'})
        return started_run

    @pytest.fixture
    def changed_outside_run(self, started_run: PlanRun) -> PlanRun:
        started_run.sample.write_files({'src/demo/extra.py': 'EXTRA = 1\n'})
        return started_run

    def test_a_brief_names_the_slice_files(self, ordered_run: PlanRun) -> None:
        _, output = ordered_run.run_command('brief', 'use-policy')
        assert 'src/demo/urls.py' in output

    def test_a_change_inside_the_plan_stays_in_scope(self, changed_inside_run: PlanRun) -> None:
        exit_code, _ = changed_inside_run.run_command('scope', '--slice', 'use-policy')
        assert exit_code == ExitCode.CLEAN

    def test_a_change_outside_the_plan_strays(self, changed_outside_run: PlanRun) -> None:
        exit_code, output = changed_outside_run.run_command('scope')
        assert exit_code == ExitCode.PROBLEMS
        assert 'src/demo/extra.py' in output

    def test_scope_before_start_cannot_run(self, ordered_run: PlanRun) -> None:
        exit_code, _ = ordered_run.run_command('scope')
        assert exit_code == ExitCode.CANNOT_RUN

    def test_a_brief_names_the_plugin_tools_folder(self, ordered_run: PlanRun) -> None:
        tools_folder = ordered_run.root.joinpath('plugin', 'bin')
        _, output = ordered_run.run_command(
            '--plugin-root', str(tools_folder.parent), 'brief', 'add-policy'
        )
        assert str(tools_folder) in output


def start_run(tmp_path_factory: pytest.TempPathFactory, files: dict[str, str]) -> PlanRun:
    run = create_run(tmp_path_factory.mktemp('started'))
    run.sample.write_files(files)
    run.write_plan(DATA_PLAN)
    exit_code, _ = run.run_command('start')
    assert exit_code == ExitCode.CLEAN
    return run


words = st.text(st.sampled_from('abc'), min_size=1, max_size=5)


class TestScopeAfterCommit:
    planned_paths = st.sampled_from(('src/demo/policy.py', 'src/demo/urls.py'))
    unplanned_paths = words.map('src/demo/extra_{}.py'.format)

    @given(planned=planned_paths, unplanned=unplanned_paths)
    def test_committed_changes_are_sorted_by_whether_they_were_planned(
        self, tmp_path_factory: pytest.TempPathFactory, *, planned: str, unplanned: str
    ) -> None:
        run = start_run(tmp_path_factory, {'data.txt': ''})
        run.sample.commit_files('work', {planned: 'DONE = 1\n', unplanned: 'EXTRA = 1\n'})
        exit_code, output = run.run_command('scope')
        assert exit_code == ExitCode.PROBLEMS
        assert output == (
            f'Changed in the plan:\n\t{planned}\n'
            'Changed in other slices:\n\tnone\n'
            f'Changed outside the plan:\n\t{unplanned}\n'
        )


class TestBehavior:
    @given(before=words, after=words)
    @example(before='a', after='a').via('unchanged output')
    @example(before='a', after='b').via('changed output')
    def test_exit_and_diff_say_whether_the_output_changed(
        self, tmp_path_factory: pytest.TempPathFactory, *, before: str, after: str
    ) -> None:
        run = start_run(tmp_path_factory, {'data.txt': f'{before}\n'})
        run.sample.write_files({'data.txt': f'{after}\n'})
        exit_code, output = run.run_command('behavior')
        changed = before != after
        assert exit_code == (ExitCode.PROBLEMS if changed else ExitCode.CLEAN)
        assert (f'+{after}' in output.splitlines()) == changed

    @given(word=words)
    def test_a_command_added_after_start_is_refused(
        self, tmp_path_factory: pytest.TempPathFactory, *, word: str
    ) -> None:
        run = start_run(tmp_path_factory, {'data.txt': ''})
        run.write_plan(f'{ORDERED_PLAN}behavior_commands: [cat data.txt, echo {word}]\n')
        exit_code, output = run.run_command('behavior')
        assert exit_code == ExitCode.CANNOT_RUN
        assert f'echo {word}' in output


class TestStart:
    refused_commands = st.sampled_from((
        'no-such-command-here',
        'echo x >> seen.txt; wc -l < seen.txt',
    ))

    @given(command=refused_commands)
    def test_a_refused_command_leaves_the_earlier_baseline(
        self, tmp_path_factory: pytest.TempPathFactory, *, command: str
    ) -> None:
        run = start_run(tmp_path_factory, {'data.txt': 'first\n'})
        baseline_path = run.root.joinpath('.python-agent-tools', 'baseline.json')
        recorded = baseline_path.read_bytes()
        run.sample.write_files({'data.txt': 'second\n'})
        run.write_plan(f"{ORDERED_PLAN}behavior_commands: [cat data.txt, '{command}']\n")
        exit_code, _ = run.run_command('start')
        assert exit_code == ExitCode.CANNOT_RUN
        assert baseline_path.read_bytes() == recorded


class TestBeforeStart:
    @given(command=st.sampled_from(('behavior', 'definitions')))
    def test_a_comparison_cannot_run(
        self, tmp_path_factory: pytest.TempPathFactory, *, command: str
    ) -> None:
        run = create_run(tmp_path_factory.mktemp('unstarted'))
        run.write_plan(DATA_PLAN)
        exit_code, output = run.run_command(command)
        assert exit_code == ExitCode.CANNOT_RUN
        assert 'worker-plan start' in output


class TestDefinitions:
    @given(name=words.map('read_{}'.format), value=st.integers(0, 99))
    def test_a_move_passes_and_a_changed_body_does_not(
        self, tmp_path_factory: pytest.TempPathFactory, *, name: str, value: int
    ) -> None:
        source = f'def {name}():\n    return {value}\n'
        run = start_run(tmp_path_factory, {'data.txt': '', 'src/demo/urls.py': source})
        run.sample.write_files({'src/demo/urls.py': '', 'src/demo/moved.py': source})
        moved_code, _ = run.run_command('definitions')
        assert moved_code == ExitCode.CLEAN
        run.sample.write_files({'src/demo/moved.py': f'def {name}():\n    return {value + 1}\n'})
        changed_code, _ = run.run_command('definitions')
        assert changed_code == ExitCode.PROBLEMS
