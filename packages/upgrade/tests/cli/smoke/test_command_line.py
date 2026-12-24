"""The python-upgrade commands run in-process over a small project."""

import os
from dataclasses import dataclass
from io import StringIO
from typing import TYPE_CHECKING

import pytest
from python_agent_tools_core.testing.projects import ProjectBuilder
from python_idioms.adapters.console import StandardIO
from python_upgrade.cli import main
from python_upgrade.testing.services import FolderIndex, StandInUv

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandRun:
    exit_code: int
    output: str
    errors: str


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandLine:
    root: Path
    index: str = ''

    def run(self, command: str, *arguments: str) -> CommandRun:
        output, errors = StringIO(), StringIO()
        exit_code = main(
            [command, '--root', str(self.root), *arguments],
            streams=StandardIO(stdout=output, stderr=errors),
        )
        return CommandRun(exit_code=exit_code, output=output.getvalue(), errors=errors.getvalue())


class TestCommands:
    @pytest.fixture
    def command_line(self, tmp_path: Path) -> CommandLine:
        ProjectBuilder(root=tmp_path).write('.python-version', '3.14\n')
        return CommandLine(root=tmp_path)

    @pytest.fixture
    def blocked_command_line(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> Iterator[CommandLine]:
        ProjectBuilder(root=tmp_path).write(
            'pyproject.toml', '[project]\nrequires-python = ">=3.12"\n'
        )
        StandInUv(folder=tmp_path).install('[[packages]]\nname = "box"\nversion = "1.0"\n')
        monkeypatch.setenv('PATH', str(tmp_path), prepend=os.pathsep)
        index = FolderIndex(folder=tmp_path.joinpath('index'))
        index.publish(
            'box',
            '1.0',
            {
                'info': {'requires_python': '<3.14'},
                'urls': [{'filename': 'box-1.0-py3-none-any.whl'}],
            },
        )
        with index.serve() as url:
            yield CommandLine(root=tmp_path, index=url)

    def test_settings_marks_the_old_version(self, command_line: CommandLine) -> None:
        run = command_line.run('settings', '3.15')
        assert run.exit_code == 1
        assert run.output == 'OLD .python-version:1: 3.14\n1 of 1 are behind 3.15\n'

    def test_settings_is_clean_at_the_target(self, command_line: CommandLine) -> None:
        assert command_line.run('settings', '3.14').exit_code == 0

    def test_changes_prints_the_covered_versions(self, command_line: CommandLine) -> None:
        run = command_line.run('changes', '3.15', '--since', '3.14')
        assert run.exit_code == 0
        assert 'name: frozendict' in run.output

    def test_changes_fails_when_a_version_is_not_covered(self, command_line: CommandLine) -> None:
        run = command_line.run('changes', '3.99', '--since', '3.14')
        assert run.exit_code == 1
        assert 'NOT COVERED 3.99' in run.output

    def test_a_target_that_is_not_newer_is_refused(self, command_line: CommandLine) -> None:
        run = command_line.run('changes', '3.14', '--since', '3.14')
        assert run.exit_code == 2
        assert run.errors == 'python-upgrade: 3.14 is not newer than 3.14\n'

    def test_packages_needs_a_dependency_file(self, command_line: CommandLine) -> None:
        run = command_line.run('packages', '3.15')
        assert run.exit_code == 2
        assert 'pyproject.toml' in run.errors

    def test_packages_names_the_blocker_and_the_highest_version(
        self, blocked_command_line: CommandLine
    ) -> None:
        run = blocked_command_line.run('packages', '3.15', '--index', blocked_command_line.index)
        assert run.exit_code == 1
        assert '- box 1.0 declares requires-python <3.14' in run.output
        assert run.output.endswith('the highest version every package allows is 3.13\n')

    def test_packages_supports_a_version_below_the_limit(
        self, blocked_command_line: CommandLine
    ) -> None:
        run = blocked_command_line.run('packages', '3.13', '--index', blocked_command_line.index)
        assert run.exit_code == 0
        assert run.output.endswith('SUPPORTED on 3.13: all 1 packages\n')
