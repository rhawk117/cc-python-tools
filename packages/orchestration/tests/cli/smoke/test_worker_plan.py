from typing import TYPE_CHECKING

import pytest
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.testing.command_runs import (
    ORDERED_PLAN,
    create_worker_plan_harness,
    run_worker_plan,
)

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.testing.command_runs import CommandResult, WorkerPlanHarness

UV_PROJECT = """\
[project]
name = "app"
version = "0.1.0"
dependencies = ["ruff", "pytest"]
"""


CONTENDED_PLAN = ORDERED_PLAN.replace('    after: [add-policy]\n', '').replace(
    'src/demo/policy.py', 'src/demo/urls.py'
)
BUILD_KEYS = """\
conventions: project
check_commands: [uv run pytest -q]
stages: [build]
"""


def run_project(folder: Path) -> CommandResult:
    return run_worker_plan(folder, 'project')


@pytest.fixture
def uv_project(tmp_path: Path) -> Path:
    folder = tmp_path.joinpath('app')
    folder.mkdir()
    folder.joinpath('pyproject.toml').write_text(UV_PROJECT, encoding='utf-8')
    folder.joinpath('uv.lock').write_text('', encoding='utf-8')
    return folder.resolve()


@pytest.fixture
def plan_run(tmp_path: Path) -> WorkerPlanHarness:
    return create_worker_plan_harness(tmp_path.joinpath('repo'))


@pytest.fixture
def ordered_run(plan_run: WorkerPlanHarness) -> WorkerPlanHarness:
    plan_run.write_plan(ORDERED_PLAN)
    return plan_run


class TestProjectSearch:
    @pytest.fixture
    def subfolder(self, uv_project: Path) -> Path:
        folder = uv_project.joinpath('src', 'app')
        folder.mkdir(parents=True)
        return folder

    @pytest.fixture
    def inner_repository(self, uv_project: Path) -> Path:
        return SampleRepository.create(uv_project.joinpath('inner')).root

    def test_a_subfolder_prints_what_the_project_root_prints(
        self, uv_project: Path, subfolder: Path
    ) -> None:
        assert run_project(subfolder) == run_project(uv_project)

    def test_the_output_names_the_folder_that_was_found(
        self, uv_project: Path, subfolder: Path
    ) -> None:
        output = run_project(subfolder).output
        assert f'project folder: {uv_project} (run the check commands there)' in output

    def test_a_folder_outside_git_is_reported_on_success(self, uv_project: Path) -> None:
        output = run_project(uv_project).output
        assert 'git repository: no' in output.splitlines()

    def test_a_folder_outside_git_is_reported_on_refusal(self, tmp_path: Path) -> None:
        output = run_project(tmp_path).output
        [line] = output.splitlines()
        assert line == 'git repository: no'

    @pytest.fixture
    def repository_folder(self, tmp_path: Path) -> Path:
        return SampleRepository.create(tmp_path.joinpath('repo')).root

    def test_a_folder_inside_git_is_reported(self, repository_folder: Path) -> None:
        output = run_project(repository_folder).output
        [line] = output.splitlines()
        assert line == 'git repository: yes'

    def test_the_search_stops_at_the_repository_root(self, inner_repository: Path) -> None:
        exit_code = run_project(inner_repository).exit_code
        assert exit_code == ExitCode.CANNOT_RUN


class TestLockedProjectWins:
    workspace_table = '\n[tool.uv.workspace]\nmembers = ["packages/*"]\n'
    member_table = '\n[tool.uv.sources]\ncore = { workspace = true }\n'

    @pytest.fixture
    def member(self, uv_project: Path) -> Path:
        uv_project.joinpath('pyproject.toml').write_text(
            UV_PROJECT + self.workspace_table, encoding='utf-8'
        )
        folder = uv_project.joinpath('packages', 'member')
        folder.mkdir(parents=True)
        folder.joinpath('pyproject.toml').write_text(self.member_table, encoding='utf-8')
        return folder

    @pytest.fixture
    def below_member(self, member: Path) -> Path:
        folder = member.joinpath('src')
        folder.mkdir()
        return folder

    @pytest.fixture
    def nested_project(self, member: Path) -> Path:
        member.joinpath('uv.lock').write_text('', encoding='utf-8')
        return member

    @pytest.fixture
    def unlocked_table_folder(self, tmp_path: Path) -> Path:
        tmp_path.joinpath('pyproject.toml').write_text(self.member_table, encoding='utf-8')
        return tmp_path

    def test_a_member_prints_what_the_workspace_root_prints(
        self, uv_project: Path, member: Path
    ) -> None:
        assert run_project(member) == run_project(uv_project)

    def test_a_folder_below_a_member_prints_what_the_workspace_root_prints(
        self, uv_project: Path, below_member: Path
    ) -> None:
        assert run_project(below_member) == run_project(uv_project)

    def test_a_nested_project_with_its_own_lock_wins(self, nested_project: Path) -> None:
        output = run_project(nested_project).output
        assert f'project folder: {nested_project} (run the check commands there)' in output

    def test_a_uv_table_counts_when_no_folder_is_locked(self, unlocked_table_folder: Path) -> None:
        exit_code = run_project(unlocked_table_folder).exit_code
        assert exit_code == ExitCode.CLEAN


class TestProject:
    @pytest.fixture
    def plain_folder(self, tmp_path: Path) -> Path:
        folder = tmp_path.joinpath('plain')
        folder.mkdir()
        return folder

    def test_a_uv_project_lists_the_check_commands_it_has(self, uv_project: Path) -> None:
        result = run_project(uv_project)
        assert result.exit_code == ExitCode.CLEAN
        assert 'uv run ruff check' in result.output
        assert 'uv run pytest -q' in result.output
        assert 'missing: type checker' in result.output

    def test_a_folder_without_uv_cannot_run(self, plain_folder: Path) -> None:
        result = run_project(plain_folder)
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert 'only uv projects are supported' in result.error
        assert 'uv.toml' in result.error
        assert '[tool.uv]' in result.error
        assert 'uv lock' in result.error


class TestCheck:
    @pytest.fixture
    def keyed_run(self, plan_run: WorkerPlanHarness) -> WorkerPlanHarness:
        plan_run.write_plan(BUILD_KEYS + ORDERED_PLAN)
        return plan_run

    @pytest.fixture
    def contended_run(self, plan_run: WorkerPlanHarness) -> WorkerPlanHarness:
        plan_run.write_plan(CONTENDED_PLAN)
        return plan_run

    @pytest.fixture
    def unknown_key_run(self, plan_run: WorkerPlanHarness) -> WorkerPlanHarness:
        plan_run.write_plan(ORDERED_PLAN.replace('goal:', 'goals:'))
        return plan_run

    def assert_check_exits(self, plan_run: WorkerPlanHarness, expected: ExitCode) -> str:
        result = plan_run.run_command('check')
        assert result.exit_code == expected
        return result.output

    def test_an_ordered_plan_runs_in_two_waves(self, ordered_run: WorkerPlanHarness) -> None:
        output = self.assert_check_exits(ordered_run, ExitCode.CLEAN)
        assert 'Wave 2' in output

    def test_a_plan_without_the_build_keys_passes_with_warnings(
        self, ordered_run: WorkerPlanHarness
    ) -> None:
        output = self.assert_check_exits(ordered_run, ExitCode.CLEAN)
        warnings = [line for line in output.splitlines() if line.startswith('warning: ')]
        assert {line.split()[-2] for line in warnings} == {
            'conventions',
            'check_commands',
            'stages',
        }

    def test_a_plan_with_the_build_keys_gets_no_warning(self, keyed_run: WorkerPlanHarness) -> None:
        output = self.assert_check_exits(keyed_run, ExitCode.CLEAN)
        assert 'warning:' not in output

    def test_a_plan_with_problems_still_gets_warnings(
        self, contended_run: WorkerPlanHarness
    ) -> None:
        output = self.assert_check_exits(contended_run, ExitCode.PROBLEMS)
        assert 'records no check commands' in output

    def test_contended_slices_are_problems(self, contended_run: WorkerPlanHarness) -> None:
        output = self.assert_check_exits(contended_run, ExitCode.PROBLEMS)
        assert 'src/demo/urls.py' in output

    def test_an_unknown_key_cannot_run(self, unknown_key_run: WorkerPlanHarness) -> None:
        self.assert_check_exits(unknown_key_run, ExitCode.CANNOT_RUN)


class TestBriefAndScope:
    @pytest.fixture
    def started_run(self, ordered_run: WorkerPlanHarness) -> WorkerPlanHarness:
        ordered_run.run_command('start')
        return ordered_run

    @pytest.fixture
    def changed_inside_run(self, started_run: WorkerPlanHarness) -> WorkerPlanHarness:
        started_run.sample.write_files({'src/demo/urls.py': 'URLS = ("a",)\n'})
        return started_run

    @pytest.fixture
    def changed_outside_run(self, started_run: WorkerPlanHarness) -> WorkerPlanHarness:
        started_run.sample.write_files({'src/demo/extra.py': 'EXTRA = 1\n'})
        return started_run

    def test_a_brief_names_the_slice_files(self, ordered_run: WorkerPlanHarness) -> None:
        output = ordered_run.run_command('brief', 'use-policy').output
        assert 'src/demo/urls.py' in output

    def test_a_change_inside_the_plan_stays_in_scope(
        self, changed_inside_run: WorkerPlanHarness
    ) -> None:
        exit_code = changed_inside_run.run_command('scope', '--slice', 'use-policy').exit_code
        assert exit_code == ExitCode.CLEAN

    def test_a_change_outside_the_plan_strays(self, changed_outside_run: WorkerPlanHarness) -> None:
        result = changed_outside_run.run_command('scope')
        assert result.exit_code == ExitCode.PROBLEMS
        assert 'src/demo/extra.py' in result.output

    def test_scope_before_start_cannot_run(self, ordered_run: WorkerPlanHarness) -> None:
        exit_code = ordered_run.run_command('scope').exit_code
        assert exit_code == ExitCode.CANNOT_RUN

    def test_a_brief_names_the_plugin_tools_folder(self, ordered_run: WorkerPlanHarness) -> None:
        tools_folder = ordered_run.root.joinpath('plugin', 'bin')
        result = ordered_run.run_command(
            '--plugin-root', str(tools_folder.parent), 'brief', 'add-policy'
        )
        assert str(tools_folder) in result.output
