"""Run the plugin's bin commands against a stand-in uv that installs a recording tool."""

import asyncio
import os
import tomllib
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

SERVER_COMMAND = 'python-docs-mcp'
STAND_IN_UV = """\
#!/bin/sh
mkdir -p "$UV_PROJECT_ENVIRONMENT/bin"
for name in conventions idiom-check python-upgrade suite-audit test-harness worker-plan; do
  cp "$RECORDING_TOOL" "$UV_PROJECT_ENVIRONMENT/bin/$name"
done
"""
FAILING_UV = """\
#!/bin/sh
echo 'no network' >&2
exit 1
"""
RECORDING_TOOL = """\
#!/bin/sh
echo "tool=$0"
echo "environment=${UV_PROJECT_ENVIRONMENT-unset}"
for argument in "$@"; do echo "argument=$argument"; done
"""


def write_script(path: Path, source: str) -> Path:
    path.write_text(source, encoding='utf-8')
    path.chmod(0o755)
    return path


def read_script_names(project_file: Path) -> set[str]:
    project = tomllib.loads(project_file.read_text('utf-8'))['project']
    return set(project.get('scripts', {}))


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandOutcome:
    exit_code: int | None
    stdout: str
    stderr: str


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandSandbox:
    plugin_root: Path
    folder: Path

    @property
    def cache(self) -> Path:
        return self.folder.joinpath('cache')

    async def run_command(self, name: str, *arguments: str, uv: str) -> CommandOutcome:
        write_script(self.folder.joinpath('uv'), uv)
        tool = write_script(self.folder.joinpath('recording-tool'), RECORDING_TOOL)
        inherited = {key: value for key, value in os.environ.items() if not key.startswith('UV_')}
        environment = {
            **inherited,
            'PATH': f'{self.folder}{os.pathsep}{inherited["PATH"]}',
            'XDG_CACHE_HOME': str(self.cache),
            'RECORDING_TOOL': str(tool),
        }
        process = await asyncio.create_subprocess_exec(
            str(self.plugin_root.joinpath('bin', name)),
            *arguments,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=environment,
        )
        stdout, stderr = await process.communicate()
        return CommandOutcome(
            exit_code=process.returncode, stdout=stdout.decode(), stderr=stderr.decode()
        )


@pytest.mark.unit
class TestCommandFiles:
    def test_every_package_command_has_a_wrapper(self, repository_root: Path) -> None:
        project_files = repository_root.glob('packages/*/pyproject.toml')
        declared = set().union(*map(read_script_names, project_files))
        wrappers = {path.name for path in repository_root.glob('bin/*')}
        assert wrappers == declared - {SERVER_COMMAND}

    def test_every_wrapper_is_executable(self, repository_root: Path) -> None:
        wrappers = repository_root.glob('bin/*')
        assert {path.name for path in wrappers if not os.access(path, os.X_OK)} == set()


@pytest.mark.integration
@pytest.mark.anyio
class TestCommandRuns:
    @pytest.fixture
    def sandbox(self, repository_root: Path, tmp_path: Path) -> CommandSandbox:
        return CommandSandbox(plugin_root=repository_root, folder=tmp_path)

    async def test_arguments_reach_the_command_unchanged(self, sandbox: CommandSandbox) -> None:
        outcome = await sandbox.run_command('test-harness', 'check', 'a b.py', uv=STAND_IN_UV)
        arguments = [line for line in outcome.stdout.splitlines() if line.startswith('argument=')]
        assert arguments == ['argument=check', 'argument=a b.py']

    async def test_the_tool_is_installed_in_the_cache(self, sandbox: CommandSandbox) -> None:
        outcome = await sandbox.run_command('conventions', uv=STAND_IN_UV)
        assert outcome.stdout.startswith(f'tool={sandbox.cache}')

    async def test_the_environment_override_stays_out_of_the_command(
        self, sandbox: CommandSandbox
    ) -> None:
        outcome = await sandbox.run_command('test-harness', uv=STAND_IN_UV)
        assert 'environment=unset' in outcome.stdout.splitlines()

    async def test_a_brief_command_receives_the_plugin_root(self, sandbox: CommandSandbox) -> None:
        outcome = await sandbox.run_command('worker-plan', 'check', uv=STAND_IN_UV)
        assert f'argument={sandbox.plugin_root}' in outcome.stdout.splitlines()

    async def test_a_failed_install_cannot_run(self, sandbox: CommandSandbox) -> None:
        outcome = await sandbox.run_command('suite-audit', uv=FAILING_UV)
        assert outcome.exit_code == 2
        assert 'no network' in outcome.stderr
