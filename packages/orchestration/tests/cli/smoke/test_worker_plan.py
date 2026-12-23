import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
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
        std = StandardIO(stdout=stdout, stderr=io.StringIO())
        exit_code = main([*arguments, '--root', str(self.root)], std=std)
        return exit_code, stdout.getvalue()


@pytest.fixture
def plan_run(tmp_path: Path) -> PlanRun:
    sample = SampleRepository.create(tmp_path.joinpath('repo'))
    sample.commit_files('initial import', {'src/demo/urls.py': 'URLS = ()\n'})
    return PlanRun(sample=sample, root=sample.root)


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


UV_PROJECT = """\
[project]
name = "app"
version = "0.1.0"
dependencies = ["ruff", "pytest"]
"""


def run_project(folder: Path) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    std = StandardIO(stdout=stdout, stderr=stderr)
    exit_code = main(['project', '--root', str(folder)], std=std)
    return exit_code, stdout.getvalue(), stderr.getvalue()


@pytest.fixture
def uv_project(tmp_path: Path) -> Path:
    folder = tmp_path.joinpath('app')
    folder.mkdir()
    folder.joinpath('pyproject.toml').write_text(UV_PROJECT, encoding='utf-8')
    folder.joinpath('uv.lock').write_text('', encoding='utf-8')
    return folder.resolve()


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
        _, output, _ = run_project(subfolder)
        assert f'project folder: {uv_project} (run the check commands there)' in output

    def test_a_folder_outside_git_is_reported_on_success(self, uv_project: Path) -> None:
        _, output, _ = run_project(uv_project)
        assert 'git repository: no' in output.splitlines()

    def test_a_folder_outside_git_is_reported_on_refusal(self, tmp_path: Path) -> None:
        _, output, _ = run_project(tmp_path)
        [line] = output.splitlines()
        assert line == 'git repository: no'

    def test_a_folder_inside_git_is_reported(self, plan_run: PlanRun) -> None:
        _, output, _ = run_project(plan_run.root)
        [line] = output.splitlines()
        assert line == 'git repository: yes'

    def test_the_search_stops_at_the_repository_root(self, inner_repository: Path) -> None:
        exit_code, _, _ = run_project(inner_repository)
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
        _, output, _ = run_project(nested_project)
        assert f'project folder: {nested_project} (run the check commands there)' in output

    def test_a_uv_table_counts_when_no_folder_is_locked(self, unlocked_table_folder: Path) -> None:
        exit_code, _, _ = run_project(unlocked_table_folder)
        assert exit_code == ExitCode.CLEAN


class TestProject:
    @pytest.fixture
    def plain_folder(self, tmp_path: Path) -> Path:
        folder = tmp_path.joinpath('plain')
        folder.mkdir()
        return folder

    def test_a_uv_project_lists_the_check_commands_it_has(self, uv_project: Path) -> None:
        exit_code, output, _ = run_project(uv_project)
        assert exit_code == ExitCode.CLEAN
        assert 'uv run ruff check' in output
        assert 'uv run pytest -q' in output
        assert 'missing: type checker' in output

    def test_a_folder_without_uv_cannot_run(self, plain_folder: Path) -> None:
        exit_code, _, error = run_project(plain_folder)
        assert exit_code == ExitCode.CANNOT_RUN
        assert 'only uv projects are supported' in error
        assert 'uv.toml' in error
        assert '[tool.uv]' in error
        assert 'uv lock' in error
