import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from test_harness.console import StandardIO
from worker_orchestration.cli.worker_plan import ExitCode, main

from tests.harness.support.repositories import SampleRepository

if TYPE_CHECKING:
    from pathlib import Path

ORDERED_PLAN = """\
goal: Split the uploads module.
slices:
  - name: add-policy
    agent: python-worker
    files: [src/demo/policy.py]
    behavior: UploadPolicy reports oversized uploads.
    done_when: uv run pytest -q tests/unit/demo passes
  - name: use-policy
    agent: python-worker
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


class TestCheck:
    def test_an_ordered_plan_runs_in_two_waves(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN)
        exit_code, output = plan_run.run_command('check')
        assert exit_code == ExitCode.CLEAN
        assert 'Wave 2' in output

    def test_a_plan_without_the_build_keys_passes_with_warnings(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN)
        exit_code, output = plan_run.run_command('check')
        warnings = [line for line in output.splitlines() if line.startswith('warning: ')]
        assert exit_code == ExitCode.CLEAN
        assert {line.split()[-2] for line in warnings} == {
            'conventions',
            'check_commands',
            'stages',
        }

    def test_a_plan_with_the_build_keys_gets_no_warning(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(BUILD_KEYS + ORDERED_PLAN)
        exit_code, output = plan_run.run_command('check')
        assert exit_code == ExitCode.CLEAN
        assert 'warning:' not in output

    def test_a_plan_with_problems_still_gets_warnings(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(CONTENDED_PLAN)
        exit_code, output = plan_run.run_command('check')
        assert exit_code == ExitCode.PROBLEMS
        assert 'records no check commands' in output

    def test_contended_slices_are_problems(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(CONTENDED_PLAN)
        exit_code, output = plan_run.run_command('check')
        assert exit_code == ExitCode.PROBLEMS
        assert 'src/demo/urls.py' in output

    def test_an_unknown_key_cannot_run(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN.replace('goal:', 'goals:'))
        exit_code, _ = plan_run.run_command('check')
        assert exit_code == ExitCode.CANNOT_RUN


class TestBriefAndScope:
    def test_a_brief_names_the_slice_files(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN)
        _, output = plan_run.run_command('brief', 'use-policy')
        assert 'src/demo/urls.py' in output

    def test_a_change_inside_the_plan_stays_in_scope(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN)
        plan_run.run_command('start')
        plan_run.sample.write_files({'src/demo/urls.py': 'URLS = ("a",)\n'})
        exit_code, _ = plan_run.run_command('scope', '--slice', 'use-policy')
        assert exit_code == ExitCode.CLEAN

    def test_a_change_outside_the_plan_strays(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN)
        plan_run.run_command('start')
        plan_run.sample.write_files({'src/demo/extra.py': 'EXTRA = 1\n'})
        exit_code, output = plan_run.run_command('scope')
        assert exit_code == ExitCode.PROBLEMS
        assert 'src/demo/extra.py' in output

    def test_scope_before_start_cannot_run(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN)
        exit_code, _ = plan_run.run_command('scope')
        assert exit_code == ExitCode.CANNOT_RUN

    def test_a_brief_names_the_plugin_tools_folder(self, plan_run: PlanRun) -> None:
        plan_run.write_plan(ORDERED_PLAN)
        tools_folder = plan_run.root.joinpath('plugin', 'bin')
        _, output = plan_run.run_command(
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


class TestProject:
    def test_a_uv_project_lists_the_check_commands_it_has(self, tmp_path: Path) -> None:
        folder = tmp_path.joinpath('app')
        folder.mkdir()
        folder.joinpath('pyproject.toml').write_text(UV_PROJECT, encoding='utf-8')
        folder.joinpath('uv.lock').write_text('', encoding='utf-8')
        exit_code, output, _ = run_project(folder)
        assert exit_code == ExitCode.CLEAN
        assert 'uv run ruff check' in output
        assert 'uv run pytest -q' in output
        assert 'missing: type checker' in output

    def test_a_folder_without_uv_cannot_run(self, tmp_path: Path) -> None:
        folder = tmp_path.joinpath('plain')
        folder.mkdir()
        exit_code, _, error = run_project(folder)
        assert exit_code == ExitCode.CANNOT_RUN
        assert 'only uv projects are supported' in error
        assert 'uv.toml' in error
        assert '[tool.uv]' in error
        assert 'uv lock' in error
