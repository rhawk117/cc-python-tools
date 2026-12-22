"""The format hook, driven through its launcher as Claude Code drives it."""

import asyncio
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from python_agent_hooks.formatting import FormatHandler
from python_agent_hooks.payload import AskAnswer, ContextAnswer, HookInput, parse_hook_input

if TYPE_CHECKING:
    from python_agent_hooks.payload import HookAnswer

LAUNCHER = Path(__file__).parents[4].joinpath('scripts', 'run-hook.sh')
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
        source.write_text(UNFORMATTED, encoding='utf-8')
        return source

    def run_hook(self, source: Path, search_path: str | None = None) -> CompletedHook:
        payload = {'tool_name': 'Write', 'tool_input': {'file_path': str(source)}}
        environment = {**os.environ, 'CLAUDE_PROJECT_DIR': str(self.root)}
        environment['PATH'] = os.environ['PATH'] if search_path is None else search_path
        return asyncio.run(run_launcher(json.dumps(payload).encode(), environment))


def create_project(factory: pytest.TempPathFactory, pyproject: str) -> HookProject:
    root = factory.mktemp('project')
    root.joinpath('pyproject.toml').write_text(pyproject, encoding='utf-8')
    return HookProject(root=root)


@dataclass(slots=True, kw_only=True, frozen=True)
class FailedRun:
    script: str
    exit_code: int


def create_signal_run(signal: tuple[str, int]) -> FailedRun:
    name, number = signal
    return FailedRun(script=f'kill -{name} $$', exit_code=-number)


def create_status_run(status: int) -> FailedRun:
    return FailedRun(script=f'exit {status}', exit_code=status)


def create_uv_stand_in(factory: pytest.TempPathFactory, script: str) -> Path:
    directory = factory.mktemp('bin')
    stand_in = directory.joinpath('uv')
    stand_in.write_text(f'#!/bin/sh\n{script}\n', encoding='utf-8')
    stand_in.chmod(0o755)
    return directory


class TestFailedRun:
    failed_runs = st.one_of(
        st.sampled_from((('HUP', 1), ('KILL', 9), ('TERM', 15))).map(create_signal_run),
        st.integers(min_value=1, max_value=255).map(create_status_run),
    )

    def format_with_stand_in(
        self, factory: pytest.TempPathFactory, project: HookProject, script: str
    ) -> HookAnswer | None:
        source = project.write_source('module.py')
        handler = FormatHandler(project_dir=project.root)
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv('PATH', str(create_uv_stand_in(factory, script)))
            return asyncio.run(handler.handle(HookInput(file_path=str(source))))

    @settings(deadline=None)
    @given(run=failed_runs)
    def test_unchanged_file_reports_the_failure(
        self, tmp_path_factory: pytest.TempPathFactory, *, run: FailedRun
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        answer = self.format_with_stand_in(tmp_path_factory, project, run.script)
        failure = f'ruff format exited {run.exit_code}: no error output'
        assert answer == ContextAnswer(additional_context=failure)

    def test_unreadable_file_reports_the_failure(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        source = project.write_source('module.py')
        source.chmod(0o000)
        handler = FormatHandler(project_dir=project.root)
        with pytest.MonkeyPatch.context() as patch:
            patch.setenv('PATH', str(create_uv_stand_in(tmp_path_factory, 'exit 2')))
            answer = asyncio.run(handler.handle(HookInput(file_path=str(source))))

        assert answer == ContextAnswer(additional_context='ruff format exited 2: no error output')


class TestFormatHook:
    hostile_names = st.sampled_from((
        'two words.py',
        '$(touch pwned).py',
        '`touch pwned`.py',
        ';touch pwned;.py',
        '& touch pwned.py',
        '| touch pwned.py',
        '"quoted\'.py',
        '--version.py',
    ))
    other_names = st.sampled_from(('notes.md', 'data.json', 'module.py.txt', 'script.sh', 'py'))
    other_projects = st.sampled_from((
        '[project]\nname = "demo"\nversion = "1"\n\n[tool.ruff]\n',
        '[tool.uv]\n',
        '[tool.uv]\n\n[tool.black]\n',
        '',
    ))

    def assert_left_untouched(self, project: HookProject, name: str) -> None:
        __tracebackhide__ = True
        source = project.write_source(name)
        completed = project.run_hook(source)
        assert completed == QUIET_END
        assert source.read_text(encoding='utf-8') == UNFORMATTED

    def test_python_file_is_formatted_by_the_project_settings(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        source = project.write_source('module.py')
        completed = project.run_hook(source)
        answer = json.loads(completed.output)['hookSpecificOutput']
        assert answer['additionalContext'] == 'This file was automatically formatted.'
        assert source.read_text(encoding='utf-8') == FORMATTED

    def test_formatted_python_file_ends_quietly(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        source = project.write_source('module.py')
        source.write_text(FORMATTED, encoding='utf-8')
        completed = project.run_hook(source)
        assert completed == QUIET_END
        assert source.read_text(encoding='utf-8') == FORMATTED

    @settings(deadline=None)
    @given(name=other_names)
    def test_other_file_is_left_untouched(
        self, tmp_path_factory: pytest.TempPathFactory, *, name: str
    ) -> None:
        self.assert_left_untouched(create_project(tmp_path_factory, UV_RUFF_PROJECT), name)

    @settings(deadline=None)
    @given(pyproject=other_projects)
    def test_project_without_uv_or_ruff_is_left_untouched(
        self, tmp_path_factory: pytest.TempPathFactory, *, pyproject: str
    ) -> None:
        self.assert_left_untouched(create_project(tmp_path_factory, pyproject), 'module.py')

    def test_missing_uv_ends_quietly(self, tmp_path_factory: pytest.TempPathFactory) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        source = project.write_source('module.py')
        empty_path = str(tmp_path_factory.mktemp('empty'))
        completed = project.run_hook(source, search_path=empty_path)
        assert completed == QUIET_END
        assert source.read_text(encoding='utf-8') == UNFORMATTED

    @settings(deadline=None)
    @given(name=hostile_names)
    def test_shell_characters_name_a_file_and_run_nothing(
        self, tmp_path_factory: pytest.TempPathFactory, *, name: str
    ) -> None:
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        source = project.write_source(name)
        project.run_hook(source)
        assert source.read_text(encoding='utf-8') == FORMATTED
        assert not tuple(project.root.rglob('pwned*'))


@given(payload=st.binary())
def test_arbitrary_bytes_are_not_a_hook_input(payload: bytes) -> None:
    assert parse_hook_input(payload) is None


@given(reason=st.text())
def test_ask_answer_asks_before_the_tool_runs(reason: str) -> None:
    assert AskAnswer(reason=reason).document['hookSpecificOutput'] == {
        'hookEventName': 'PreToolUse',
        'permissionDecision': 'ask',
        'permissionDecisionReason': reason,
    }
