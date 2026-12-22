"""Format a written Python file with the ruff of the uv project it was written in."""

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_tools_core.toolchain import read_toolchain

from python_agent_hooks.payload import ContextAnswer

if TYPE_CHECKING:
    from collections.abc import Mapping

    from python_agent_hooks.payload import HookAnswer, HookInput

FORMATTER = 'ruff'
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


async def run_ruff_format(project_dir: Path, path: Path) -> CompletedFormat:
    process = await asyncio.create_subprocess_exec(
        'uv',
        'run',
        '--quiet',
        FORMATTER,
        'format',
        '--exit-non-zero-on-format',
        '--',
        str(path),
        cwd=project_dir,
        env=create_plain_environment(os.environ),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.PIPE,
    )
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

    async def handle(self, hook_input: HookInput) -> HookAnswer | None:
        path = Path(hook_input.file_path)
        if path.suffix not in self.options.python_suffixes or not self.uses_ruff:
            return None

        target = self.project_dir.joinpath(path)
        content = read_content(target)
        formatting = await run_ruff_format(self.project_dir, path)
        if not formatting.exit_code:
            return None

        changed = read_content(target) != content
        if changed and formatting.exit_code < self.options.failure_exit_code:
            return ContextAnswer(additional_context=self.options.formatted_notice)

        return ContextAnswer(additional_context=formatting.failure)
