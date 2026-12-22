"""Builders for the format hook tests, which drive the hook as Claude Code drives it."""

import asyncio
import json
import os
import shutil
import venv
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import pytest

LAUNCHER = Path(__file__).parents[3].joinpath('scripts', 'run-hook.sh')
UNFORMATTED = 'value = {"a":1}\n'
FORMATTED = "value = {'a': 1}\n"
UV_RUFF_PROJECT = "[tool.uv]\n\n[tool.ruff.format]\nquote-style = 'single'\n"


@dataclass(slots=True, kw_only=True, frozen=True)
class CompletedHook:
    exit_code: int | None
    output: str
    errors: str


QUIET_END = CompletedHook(exit_code=0, output='', errors='')


async def run_launcher(payload: bytes, environment: dict[str, str]) -> CompletedHook:
    process = await asyncio.create_subprocess_exec(
        LAUNCHER,
        'format',
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    output, errors = await process.communicate(payload)
    return CompletedHook(
        exit_code=process.returncode,
        output=output.decode(),
        errors=errors.decode(),
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class HookProject:
    root: Path

    def write_source(self, name: str) -> Path:
        source = self.root.joinpath(name)
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(UNFORMATTED, encoding='utf-8')
        return source

    def run_hook(self, source: Path, search_path: str | None = None) -> CompletedHook:
        payload = {'tool_name': 'Write', 'tool_input': {'file_path': str(source)}}
        environment = {**os.environ, 'CLAUDE_PROJECT_DIR': str(self.root)}
        environment['PATH'] = os.environ['PATH'] if search_path is None else search_path
        return asyncio.run(run_launcher(json.dumps(payload).encode(), environment))


def create_bare_project(factory: pytest.TempPathFactory, pyproject: str) -> HookProject:
    root = factory.mktemp('project')
    root.joinpath('pyproject.toml').write_text(pyproject, encoding='utf-8')
    return HookProject(root=root)


def create_environment(folder: Path) -> Path:
    venv.create(folder, symlinks=True)
    return folder


def install_ruff(environment: Path) -> None:
    ruff = shutil.which('ruff')
    assert ruff is not None
    environment.joinpath('bin', 'ruff').symlink_to(ruff)


def install_ruff_stand_in(root: Path, content: str, mode: int = 0o755) -> None:
    ruff = create_environment(root.joinpath('.venv')).joinpath('bin', 'ruff')
    ruff.write_text(content, encoding='utf-8')
    ruff.chmod(mode)


def create_project(factory: pytest.TempPathFactory, pyproject: str) -> HookProject:
    project = create_bare_project(factory, pyproject)
    install_ruff(create_environment(project.root.joinpath('.venv')))
    return project


def snapshot_environment(root: Path) -> dict[Path, int]:
    paths = (*root.rglob('.venv/**/*'), *root.rglob('uv.lock'))
    return {path: path.lstat().st_mtime_ns for path in paths}


def assert_source_kept(project: HookProject, source: Path) -> None:
    __tracebackhide__ = True
    completed = project.run_hook(source)
    assert completed == QUIET_END
    assert source.read_text(encoding='utf-8') == UNFORMATTED


def assert_left_untouched(project: HookProject, name: str) -> None:
    __tracebackhide__ = True
    assert_source_kept(project, project.write_source(name))
