"""Format a written Python file with the ruff of the uv project it was written in."""

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_tools_core.services.project_root import find_path_inside
from python_agent_tools_core.services.toolchain import read_toolchain

from python_agent_hooks.schemas.payload import ContextAnswer

if TYPE_CHECKING:
    from collections.abc import Mapping

    from python_agent_hooks.schemas.payload import HookAnswer, HookInput

FORMATTER = 'ruff'
ENVIRONMENT_VARIABLE = 'UV_PROJECT_ENVIRONMENT'
ENVIRONMENT_NAME = '.venv'
COLOR_VARIABLES = frozenset({'CLICOLOR_FORCE', 'FORCE_COLOR'})


@dataclass(slots=True, kw_only=True, frozen=True)
class FormatOptions:
    python_suffixes: tuple[str, ...] = ('.py', '.pyi')
    formatted_notice: str = 'This file was automatically formatted.'
    failure_exit_code: int = 2


@dataclass(slots=True, kw_only=True, frozen=True)
class CompletedFormat:
    exit_code: int
    errors: str

    @property
    def failure(self) -> str:
        detail = next(iter(self.errors.splitlines()), 'no error output')
        return f'ruff format exited {self.exit_code}: {detail}'


def create_plain_environment(environ: Mapping[str, str]) -> dict[str, str]:
    plain = {name: value for name, value in environ.items() if name not in COLOR_VARIABLES}
    plain['NO_COLOR'] = '1'
    return plain


def read_content(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b''


def find_project_environment(project_dir: Path) -> Path | None:
    if configured := os.environ.get(ENVIRONMENT_VARIABLE):
        return project_dir.joinpath(configured)

    folders = (project_dir, *project_dir.parents)
    candidates = (folder.joinpath(ENVIRONMENT_NAME) for folder in folders)
    return next((candidate for candidate in candidates if candidate.is_dir()), None)


def find_ruff_executable(project_dir: Path) -> Path | None:
    if not (environment := find_project_environment(project_dir)):
        return None

    executable = environment.joinpath('bin', FORMATTER)
    if not executable.is_file():
        return None

    return executable


async def run_ruff_format(project_dir: Path, ruff: Path, path: Path) -> CompletedFormat | None:
    try:
        process = await asyncio.create_subprocess_exec(
            ruff,
            'format',
            '--force-exclude',
            '--exit-non-zero-on-format',
            '--',
            str(path),
            cwd=project_dir,
            env=create_plain_environment(os.environ),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError:
        return None

    _, errors = await process.communicate()
    return CompletedFormat(
        exit_code=process.returncode or 0,
        errors=errors.decode(errors='replace'),
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class FormatHandler:
    project_dir: Path
    options: FormatOptions = field(default_factory=FormatOptions)

    @property
    def uses_ruff(self) -> bool:
        toolchain = read_toolchain(self.project_dir)
        return toolchain.uv and FORMATTER in toolchain.formatters

    def covers(self, path: Path) -> bool:
        if path.suffix not in self.options.python_suffixes or not self.uses_ruff:
            return False

        return find_path_inside(self.project_dir, path) is not None

    async def handle(self, hook_input: HookInput) -> HookAnswer | None:
        path = Path(hook_input.file_path)
        if not self.covers(path):
            return None

        if not (ruff := find_ruff_executable(self.project_dir)):
            return None

        target = self.project_dir.joinpath(path)
        content = read_content(target)
        formatting = await run_ruff_format(self.project_dir, ruff, path)
        if not formatting or not formatting.exit_code:
            return None

        changed = read_content(target) != content
        if changed and formatting.exit_code < self.options.failure_exit_code:
            return ContextAnswer(
                event='PostToolUse',
                additional_context=self.options.formatted_notice,
            )

        return ContextAnswer(event='PostToolUse', additional_context=formatting.failure)
