"""The format hook, driven through its launcher as Claude Code drives it."""

import asyncio
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from hypothesis import example, given, settings
from hypothesis import strategies as st
from python_agent_hooks.formatting import FormatHandler
from python_agent_hooks.payload import AskAnswer, ContextAnswer, HookInput, parse_hook_input
from python_agent_hooks.testing.projects import (
    FORMATTED,
    LEFT_UNTOUCHED,
    QUIET_END,
    UNFORMATTED,
    UV_RUFF_PROJECT,
    create_bare_project,
    create_project,
    install_ruff_stand_in,
)

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from python_agent_hooks.payload import HookAnswer
    from python_agent_hooks.testing.projects import HookProject


@dataclass(slots=True, kw_only=True, frozen=True)
class FailedRun:
    script: str
    exit_code: int


def create_signal_run(signal: tuple[str, int]) -> FailedRun:
    name, number = signal
    return FailedRun(script=f'kill -{name} $$', exit_code=-number)


def create_status_run(status: int) -> FailedRun:
    return FailedRun(script=f'exit {status}', exit_code=status)


def create_stand_in_project(factory: pytest.TempPathFactory, script: str) -> HookProject:
    project = create_bare_project(factory, UV_RUFF_PROJECT)
    install_ruff_stand_in(project.root, f'#!/bin/sh\n{script}\n')
    return project


class TestFailedRun:
    failed_runs = st.one_of(
        st.sampled_from((('HUP', 1), ('KILL', 9), ('TERM', 15))).map(create_signal_run),
        st.integers(min_value=1, max_value=255).map(create_status_run),
    )

    def format_source(self, project: HookProject, source: Path) -> HookAnswer | None:
        handler = FormatHandler(project_dir=project.root)
        return asyncio.run(handler.handle(HookInput(file_path=str(source))))

    @settings(deadline=None)
    @given(run=failed_runs)
    def test_unchanged_file_reports_the_failure(
        self, tmp_path_factory: pytest.TempPathFactory, *, run: FailedRun
    ) -> None:
        project = create_stand_in_project(tmp_path_factory, run.script)
        answer = self.format_source(project, project.write_source('module.py'))
        failure = f'ruff format exited {run.exit_code}: no error output'
        assert answer == ContextAnswer(event='PostToolUse', additional_context=failure)

    def test_unreadable_file_reports_the_failure(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        project = create_stand_in_project(tmp_path_factory, 'exit 2')
        source = project.write_source('module.py')
        source.chmod(0o000)
        answer = self.format_source(project, source)
        assert answer == ContextAnswer(
            event='PostToolUse', additional_context='ruff format exited 2: no error output'
        )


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
    black_with_ruff_lint = '[tool.uv]\n\n[tool.black]\n\n[tool.ruff.lint]\nselect = ["E"]\n'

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
        project = create_project(tmp_path_factory, UV_RUFF_PROJECT)
        assert project.format_new_source(name) == LEFT_UNTOUCHED

    @settings(deadline=None)
    @given(pyproject=other_projects)
    @example(pyproject=black_with_ruff_lint).via('black formats, ruff only lints')
    def test_project_without_uv_or_ruff_is_left_untouched(
        self, tmp_path_factory: pytest.TempPathFactory, *, pyproject: str
    ) -> None:
        project = create_project(tmp_path_factory, pyproject)
        assert project.format_new_source('module.py') == LEFT_UNTOUCHED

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
