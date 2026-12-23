from collections import Counter
from typing import TYPE_CHECKING

from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.testing.command_runs import (
    ORDERED_PLAN,
    create_worker_plan_harness,
)

if TYPE_CHECKING:
    import pytest
    from worker_orchestration.testing.command_runs import WorkerPlanHarness

DATA_PLAN = ORDERED_PLAN + 'behavior_commands: [cat data.txt]\n'


def start_run(tmp_path_factory: pytest.TempPathFactory, files: dict[str, str]) -> WorkerPlanHarness:
    run = create_worker_plan_harness(tmp_path_factory.mktemp('started'))
    run.sample.write_files(files)
    run.write_plan(DATA_PLAN)
    exit_code = run.run_command('start').exit_code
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
        result = run.run_command('scope')
        assert result.exit_code == ExitCode.PROBLEMS
        assert result.output == (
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
        result = run.run_command('behavior')
        changed = before != after
        assert result.exit_code == (ExitCode.PROBLEMS if changed else ExitCode.CLEAN)
        assert (f'+{after}' in result.output.splitlines()) == changed

    @given(word=words)
    def test_a_command_added_after_start_is_refused(
        self, tmp_path_factory: pytest.TempPathFactory, *, word: str
    ) -> None:
        run = start_run(tmp_path_factory, {'data.txt': ''})
        run.write_plan(f'{ORDERED_PLAN}behavior_commands: [cat data.txt, echo {word}]\n')
        result = run.run_command('behavior')
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert f'echo {word}' in result.error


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
        exit_code = run.run_command('start').exit_code
        assert exit_code == ExitCode.CANNOT_RUN
        assert baseline_path.read_bytes() == recorded


class TestTimeout:
    timeouts = st.sampled_from((0.1, 0.2, 0.3))
    slept_command = 'exec sleep "$(cat delay.txt)"'
    slow_plan = f"{ORDERED_PLAN}behavior_commands: ['{slept_command}']\n"

    @given(seconds=timeouts)
    def test_a_timed_out_start_leaves_the_earlier_baseline(
        self, tmp_path_factory: pytest.TempPathFactory, *, seconds: float
    ) -> None:
        run = start_run(tmp_path_factory, {'data.txt': '', 'delay.txt': '5\n'})
        baseline_path = run.root.joinpath('.python-agent-tools', 'baseline.json')
        recorded = baseline_path.read_bytes()
        run.write_plan(self.slow_plan)
        result = run.run_command('start', '--timeout', str(seconds))
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert f'ran longer than {seconds} seconds' in result.error
        assert baseline_path.read_bytes() == recorded

    @given(seconds=timeouts)
    def test_a_timed_out_comparison_cannot_run(
        self, tmp_path_factory: pytest.TempPathFactory, *, seconds: float
    ) -> None:
        run = create_worker_plan_harness(tmp_path_factory.mktemp('slowed'))
        run.sample.write_files({'delay.txt': '0\n'})
        run.write_plan(self.slow_plan)
        started_code = run.run_command('start').exit_code
        assert started_code == ExitCode.CLEAN
        run.sample.write_files({'delay.txt': '5\n'})
        result = run.run_command('behavior', '--timeout', str(seconds))
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert f'ran longer than {seconds} seconds' in result.error


class TestRecordedRuns:
    command_names = st.lists(words, min_size=1, max_size=3, unique=True)

    @given(names=command_names)
    def test_start_prints_each_command_and_runs_it_twice(
        self, tmp_path_factory: pytest.TempPathFactory, *, names: list[str]
    ) -> None:
        run = create_worker_plan_harness(tmp_path_factory.mktemp('counted'))
        commands = [f'echo run >> {name}.log' for name in names]
        quoted = ', '.join(f"'{command}'" for command in commands)
        run.write_plan(f'{ORDERED_PLAN}behavior_commands: [{quoted}]\n')
        result = run.run_command('start')
        assert result.exit_code == ExitCode.CLEAN
        printed = [line for line in result.output.splitlines() if line.startswith('behavior ')]
        assert Counter(printed) == Counter(f'behavior command: {command}' for command in commands)
        runs = {name: run.root.joinpath(f'{name}.log').read_text('utf-8') for name in names}
        assert runs == dict.fromkeys(names, 'run\nrun\n')


class TestNoBehaviorCommands:
    @given(started=st.booleans())
    def test_behavior_is_clean_and_says_there_are_none(
        self, tmp_path_factory: pytest.TempPathFactory, *, started: bool
    ) -> None:
        run = create_worker_plan_harness(tmp_path_factory.mktemp('plain'))
        run.write_plan(ORDERED_PLAN)
        if started:
            started_code = run.run_command('start').exit_code
            assert started_code == ExitCode.CLEAN

        result = run.run_command('behavior')
        assert result.exit_code == ExitCode.CLEAN
        assert result.output == 'the plan has no behavior commands\n'


class TestBeforeStart:
    @given(command=st.sampled_from(('behavior', 'definitions')))
    def test_a_comparison_cannot_run(
        self, tmp_path_factory: pytest.TempPathFactory, *, command: str
    ) -> None:
        run = create_worker_plan_harness(tmp_path_factory.mktemp('unstarted'))
        run.write_plan(DATA_PLAN)
        result = run.run_command(command)
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert 'worker-plan start' in result.error


class TestDefinitions:
    @given(name=words.map('read_{}'.format), value=st.integers(0, 99))
    def test_a_move_passes_and_a_changed_body_does_not(
        self, tmp_path_factory: pytest.TempPathFactory, *, name: str, value: int
    ) -> None:
        source = f'def {name}():\n    return {value}\n'
        run = start_run(tmp_path_factory, {'data.txt': '', 'src/demo/urls.py': source})
        run.sample.write_files({'src/demo/urls.py': '', 'src/demo/moved.py': source})
        moved_code = run.run_command('definitions').exit_code
        assert moved_code == ExitCode.CLEAN
        run.sample.write_files({'src/demo/moved.py': f'def {name}():\n    return {value + 1}\n'})
        changed_code = run.run_command('definitions').exit_code
        assert changed_code == ExitCode.PROBLEMS
