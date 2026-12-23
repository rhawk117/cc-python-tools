"""The hooks file the plugin ships, checked by starting each command it declares."""

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from plugin.manifests import read_json_file

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

pytestmark = pytest.mark.smoke

PLUGIN_ROOT = Path(__file__).parents[2]
PLUGIN_VARIABLE = '${CLAUDE_PLUGIN_ROOT}'
LAUNCHER = PLUGIN_ROOT.joinpath('scripts', 'run-hook.sh')


@dataclass(slots=True, kw_only=True, frozen=True)
class DeclaredHook:
    event: str
    matcher: str
    command: tuple[str, ...]
    timeout: int

    @property
    def tool_names(self) -> tuple[str, ...]:
        return tuple(self.matcher.split('|'))


@dataclass(slots=True, kw_only=True, frozen=True)
class CompletedCommand:
    exit_code: int | None
    output: str
    errors: str


QUIET_END = CompletedCommand(exit_code=0, output='', errors='')


def read_declared_hooks() -> Iterator[DeclaredHook]:
    document = read_json_file(PLUGIN_ROOT.joinpath('hooks', 'hooks.json'))
    for event, groups in document['hooks'].items():
        for group in groups:
            yield from (
                DeclaredHook(
                    event=event,
                    matcher=group['matcher'],
                    command=(hook['command'], *hook['args']),
                    timeout=hook['timeout'],
                )
                for hook in group['hooks']
            )


async def run_command(
    command: tuple[str, ...],
    payload: bytes,
    environment: Mapping[str, str],
) -> CompletedCommand:
    process = await asyncio.create_subprocess_exec(
        *command,
        env=environment,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    output, errors = await process.communicate(payload)
    return CompletedCommand(
        exit_code=process.returncode,
        output=output.decode(),
        errors=errors.decode(),
    )


def create_failing_uv_environment(folder: Path, exit_code: int) -> dict[str, str]:
    uv = folder.joinpath('uv')
    uv.write_text(f'#!/bin/sh\nexit {exit_code}\n', encoding='utf-8')
    uv.chmod(0o755)
    return {**os.environ, 'PATH': os.pathsep.join((str(folder), os.environ['PATH']))}


@dataclass(slots=True, kw_only=True, frozen=True)
class HookSession:
    project_dir: Path

    def run_hook(self, command: tuple[str, ...], tool_name: str) -> CompletedCommand:
        tool_input = {'file_path': str(self.project_dir.joinpath('notes.txt')), 'command': 'true'}
        payload = {'tool_name': tool_name, 'tool_input': tool_input, 'cwd': str(self.project_dir)}
        environment = {
            **os.environ,
            'CLAUDE_PLUGIN_ROOT': str(PLUGIN_ROOT),
            'CLAUDE_PROJECT_DIR': str(self.project_dir),
        }
        words = tuple(word.replace(PLUGIN_VARIABLE, str(PLUGIN_ROOT)) for word in command)
        return asyncio.run(run_command(words, json.dumps(payload).encode(), environment))


class TestHooksManifest:
    unknown_modes = st.sampled_from(('', 'formats', 'diagnose', 'Shell'))

    @pytest.fixture
    def session(self, tmp_path: Path) -> HookSession:
        return HookSession(project_dir=tmp_path)

    def test_four_hooks_are_limited_to_their_tools(self) -> None:
        declared = {(hook.event, hook.matcher, hook.command[1:]) for hook in read_declared_hooks()}
        assert declared == {
            ('PreToolUse', 'Write|Edit', ('suppressions',)),
            ('PreToolUse', 'Write|Edit', ('settings',)),
            ('PreToolUse', 'Bash', ('shell',)),
            ('PostToolUse', 'Write|Edit', ('format',)),
        }

    def test_every_hook_has_a_timeout_in_seconds(self) -> None:
        unbounded = {hook.command for hook in read_declared_hooks() if not 0 < hook.timeout <= 600}
        assert unbounded == set()

    def test_every_declared_command_runs_quietly(self, session: HookSession) -> None:
        completed = {
            (hook.command, tool_name): session.run_hook(hook.command, tool_name)
            for hook in read_declared_hooks()
            for tool_name in hook.tool_names
        }
        failed = {started: end for started, end in completed.items() if end != QUIET_END}
        assert failed == {}

    @given(mode=unknown_modes)
    def test_unknown_mode_is_reported_without_blocking(
        self, tmp_path_factory: pytest.TempPathFactory, *, mode: str
    ) -> None:
        session = HookSession(project_dir=tmp_path_factory.mktemp('project'))
        completed = session.run_hook((str(LAUNCHER), mode), 'Write')
        assert completed == CompletedCommand(
            exit_code=0, output='', errors=f'unknown hook mode: {mode!r}\n'
        )

    @given(exit_code=st.integers(min_value=1, max_value=255))
    @example(exit_code=2).via('uv exits 2 for its own failures, which blocks a tool call')
    def test_failing_uv_does_not_block_the_tool(
        self, tmp_path_factory: pytest.TempPathFactory, *, exit_code: int
    ) -> None:
        environment = create_failing_uv_environment(tmp_path_factory.mktemp('uv'), exit_code)
        completed = asyncio.run(run_command((str(LAUNCHER), 'shell'), b'{}', environment))
        assert completed == QUIET_END
