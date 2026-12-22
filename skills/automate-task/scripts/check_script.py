# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Check a script produced by automate-task against the skill's structural contract.

Static checks run on the source; ruff and ty run afterwards when they are installed. Each
finding prints as one line, and the exit code says whether every required check passed.
"""

import argparse
import ast
import asyncio
import logging
import os
import shutil
import signal
import sys
from contextlib import suppress
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING

from structural_checks import STRUCTURAL_CHECKS, Finding, ScriptSource, Status

if TYPE_CHECKING:
    from collections.abc import Sequence

logger = logging.getLogger(__name__)

LOAD_ERRORS = (OSError, SyntaxError, UnicodeDecodeError)
PINNED_TOOL_VERSIONS = MappingProxyType({'ruff': '0.17.6', 'ty': '1.2.0'})


class ExitCode(IntEnum):
    OK = 0
    FAILED = 1
    UNREADABLE = 2
    TOOL_ERROR = 3


@dataclass(slots=True, kw_only=True, frozen=True)
class CheckOptions:
    run_tools: bool = True
    tool_timeout_seconds: float = 120.0


@dataclass(slots=True, kw_only=True, frozen=True)
class CompletedTool:
    exit_code: int | None
    output: str

    @property
    def tail(self) -> str:
        return ' | '.join(self.output.strip().splitlines()[-5:]) or 'clean'


def resolve_tool(tool: str) -> list[str] | None:
    if shutil.which(tool):
        return [tool]

    if shutil.which('uvx'):
        return ['uvx', f'{tool}@{PINNED_TOOL_VERSIONS[tool]}']

    return None


def summarize_tool_run(name: str, completed: CompletedTool) -> Finding:
    if 'No Python files found' in completed.tail:
        return Finding(check=name, status=Status.SKIP, detail='file excluded by project config')

    status = Status.PASS if completed.exit_code == 0 else Status.FAIL
    return Finding(check=name, status=status, detail=completed.tail)


def kill_process_tree(process: asyncio.subprocess.Process) -> None:
    if sys.platform == 'win32':
        with suppress(ProcessLookupError):
            process.kill()
        return

    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


async def run_process(command: Sequence[str], options: CheckOptions) -> CompletedTool:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        async with asyncio.timeout(options.tool_timeout_seconds):
            stdout, stderr = await process.communicate()
    except TimeoutError, asyncio.CancelledError:
        kill_process_tree(process)
        await process.wait()
        raise

    output = stdout.decode(errors='replace') + stderr.decode(errors='replace')
    return CompletedTool(exit_code=process.returncode, output=output)


async def fetch_failure(
    name: str, launcher: Sequence[str], options: CheckOptions
) -> Finding | None:
    if launcher[0] != 'uvx':
        return None

    probe = await run_process([*launcher, '--version'], options)
    if probe.exit_code == 0:
        return None

    detail = f'uvx could not fetch {launcher[1]}: {probe.tail}'
    return Finding(check=name, status=Status.ERROR, detail=detail)


async def run_tool(name: str, arguments: Sequence[str], options: CheckOptions) -> Finding:
    if (launcher := resolve_tool(name)) is None:
        return Finding(check=name, status=Status.SKIP, detail=f'{name} and uvx not installed')

    try:
        if (unfetched := await fetch_failure(name, launcher, options)) is not None:
            return unfetched

        completed = await run_process([*launcher, *arguments], options)
    except TimeoutError:
        detail = f'timed out after {options.tool_timeout_seconds:g}s'
        return Finding(check=name, status=Status.ERROR, detail=detail)

    return summarize_tool_run(name, completed)


async def run_type_check(path: Path, options: CheckOptions) -> Finding:
    finding = await run_tool('ty', ['check', '--output-format', 'concise', str(path)], options)
    if finding.status is not Status.FAIL:
        return finding

    return Finding(
        check='ty',
        status=Status.WARN,
        detail=f'advisory, inline dependencies may be unresolved: {finding.detail}',
    )


async def run_tool_checks(path: Path, options: CheckOptions) -> list[Finding]:
    if not options.run_tools:
        return []

    arguments = ['check', '--no-fix', '--output-format', 'concise', str(path)]
    linted = await run_tool('ruff', arguments, options)
    return [linted, await run_type_check(path, options)]


def load_source(path: Path) -> ScriptSource:
    text = path.read_text(encoding='utf-8')
    return ScriptSource(path=path, text=text, tree=ast.parse(text, filename=str(path)))


def try_load_source(path: Path) -> ScriptSource | OSError | SyntaxError | UnicodeDecodeError:
    try:
        return load_source(path)
    except LOAD_ERRORS as error:
        return error


def write_findings(findings: Sequence[Finding]) -> None:
    sys.stdout.write(''.join(f'{finding.line}\n' for finding in findings))
    sys.stdout.flush()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('script', type=Path, help='the generated script to check')
    parser.add_argument('--no-tools', action='store_true', help='skip ruff and ty')
    parser.add_argument(
        '--tool-timeout',
        type=float,
        default=CheckOptions().tool_timeout_seconds,
        metavar='SECONDS',
        help='time limit for each ruff and ty command (default: %(default)g)',
    )
    return parser


def judge_run(findings: Sequence[Finding]) -> tuple[str, ExitCode]:
    failed = [finding.check for finding in findings if finding.status is Status.FAIL]
    if failed:
        return f'FAILED: {", ".join(failed)}', ExitCode.FAILED

    errored = [finding.check for finding in findings if finding.status is Status.ERROR]
    if errored:
        return f'TOOL ERROR: {", ".join(errored)}', ExitCode.TOOL_ERROR

    return 'ALL REQUIRED CHECKS PASSED', ExitCode.OK


def main(argv: list[str] | None = None) -> int:
    arguments = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    options = CheckOptions(
        run_tools=not arguments.no_tools, tool_timeout_seconds=arguments.tool_timeout
    )
    source = try_load_source(arguments.script)
    if isinstance(source, LOAD_ERRORS):
        logger.error('cannot check %s: %s', arguments.script, source)
        return ExitCode.UNREADABLE

    structural = [check(source) for check in STRUCTURAL_CHECKS]
    write_findings(structural)
    tools = asyncio.run(run_tool_checks(source.path.resolve(), options))
    write_findings(tools)
    verdict, exit_code = judge_run([*structural, *tools])
    sys.stdout.write(f'{verdict}\n')
    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
