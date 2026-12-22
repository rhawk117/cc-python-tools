# /// script
# requires-python = ">=3.14"
# dependencies = ["msgspec"]
# ///
"""Claude Code hook: report what ruff and ty find in a Python file after it is read."""

import asyncio
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import msgspec

if TYPE_CHECKING:
    from collections.abc import Mapping


class ToolInput(msgspec.Struct, frozen=True, kw_only=True):
    file_path: str = ''


class HookInput(msgspec.Struct, frozen=True, kw_only=True):
    tool_input: ToolInput
    cwd: str = ''


class ContextOutput(msgspec.Struct, frozen=True, kw_only=True, rename='camel'):
    additional_context: str
    hook_event_name: Literal['PostToolUse'] = 'PostToolUse'


class HookResponse(msgspec.Struct, frozen=True, kw_only=True, rename='camel'):
    hook_specific_output: ContextOutput


@dataclass(slots=True, kw_only=True, frozen=True)
class HookOptions:
    python_suffixes: tuple[str, ...] = ('.py', '.pyi')
    diagnostic_pattern: str = r'^\S+:\d+:\d+: '

    def is_python_file(self, path: Path) -> bool:
        return path.suffix in self.python_suffixes

    def is_diagnostic(self, line: str) -> bool:
        return bool(re.match(self.diagnostic_pattern, line))

    def select_diagnostics(self, output: str) -> tuple[str, ...]:
        return tuple(filter(self.is_diagnostic, output.splitlines()))


@dataclass(slots=True, kw_only=True, frozen=True)
class CompletedRun:
    command: str
    exit_code: int
    output: str
    errors: str
    failure_exit_code: int

    @property
    def failed(self) -> bool:
        return self.exit_code >= self.failure_exit_code

    @property
    def failure(self) -> str:
        detail = next(iter(self.errors.splitlines()), 'no error output')
        return f'{self.command} exited {self.exit_code}: {detail}'


COLOR_VARIABLES = frozenset({'CLICOLOR_FORCE', 'FORCE_COLOR'})


def create_plain_environment(environ: Mapping[str, str]) -> dict[str, str]:
    plain = {name: value for name, value in environ.items() if name not in COLOR_VARIABLES}
    plain['NO_COLOR'] = '1'
    return plain


@dataclass(slots=True, kw_only=True, frozen=True)
class Toolchain:
    project_dir: Path
    failure_exit_code: int = 2

    async def run(self, *arguments: str) -> CompletedRun:
        process = await asyncio.create_subprocess_exec(
            'uv',
            'run',
            '--quiet',
            *arguments,
            cwd=self.project_dir,
            env=create_plain_environment(os.environ),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        output, errors = await process.communicate()
        return CompletedRun(
            command=' '.join(arguments[:2]),
            exit_code=process.returncode or 0,
            output=output.decode(),
            errors=errors.decode(),
            failure_exit_code=self.failure_exit_code,
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class DiagnoseHandler:
    toolchain: Toolchain
    options: HookOptions = field(default_factory=HookOptions)

    async def handle(self, hook_input: HookInput) -> HookResponse | None:
        path = Path(hook_input.tool_input.file_path)
        if not self.options.is_python_file(path):
            return None

        async with asyncio.TaskGroup() as group:
            ruff = group.create_task(self.run_checker('ruff', path))
            ty = group.create_task(self.run_checker('ty', path))

        if diagnostics := (*ruff.result(), *ty.result()):
            listed = '\n'.join(diagnostics)
            report = f'ruff and ty report for {path.name}:\n{listed}'
            return HookResponse(hook_specific_output=ContextOutput(additional_context=report))

        return None

    async def run_checker(self, checker: str, path: Path) -> tuple[str, ...]:
        fix_flags = ('--no-fix',) if checker == 'ruff' else ()
        arguments = (checker, 'check', *fix_flags, '--output-format', 'concise', str(path))
        checking = await self.toolchain.run(*arguments)
        if checking.failed:
            return (checking.failure,)

        return self.options.select_diagnostics(checking.output)


async def main() -> int:
    hook_input = msgspec.json.decode(sys.stdin.read(), type=HookInput)
    project_dir = Path(os.getenv('CLAUDE_PROJECT_DIR', hook_input.cwd))
    handler = DiagnoseHandler(toolchain=Toolchain(project_dir=project_dir))

    if response := await handler.handle(hook_input):
        sys.stdout.buffer.write(msgspec.json.encode(response))

    return 0


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
