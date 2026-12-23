import io
from typing import TYPE_CHECKING

import pytest
from python_idioms.adapters.console import StandardIO
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.cli.worker_plan import main
from worker_orchestration.schemas.domain_types import ExitCode

if TYPE_CHECKING:
    from pathlib import Path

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

    @pytest.fixture
    def repository_folder(self, tmp_path: Path) -> Path:
        return SampleRepository.create(tmp_path.joinpath('repo')).root

    def test_a_folder_inside_git_is_reported(self, repository_folder: Path) -> None:
        _, output, _ = run_project(repository_folder)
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
