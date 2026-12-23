"""The hooks .claude/settings.json starts in this repository, driven as Claude Code drives them."""

import asyncio
import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Literal

import msgspec
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator

type HookEvent = Literal['PreToolUse', 'PostToolUse']
type ToolName = Literal['Write', 'Edit', 'Read']

PROJECT_VARIABLE = '${CLAUDE_PROJECT_DIR}'
SHIPPED_LAUNCHER = f'{PROJECT_VARIABLE}/scripts/run-hook.sh'
SUPPRESSED_LINE = 'x = 1  # noqa: E501'


class DeclaredCommand(msgspec.Struct, frozen=True, kw_only=True):
    command: str
    args: tuple[str, ...] = ()

    def expand_words(self, project: Path) -> tuple[str, ...]:
        words = (self.command, *self.args)
        return tuple(word.replace(PROJECT_VARIABLE, str(project)) for word in words)


class HookGroup(msgspec.Struct, frozen=True, kw_only=True):
    matcher: str
    hooks: tuple[DeclaredCommand, ...]


class ProjectSettings(msgspec.Struct, frozen=True, kw_only=True):
    hooks: dict[HookEvent, tuple[HookGroup, ...]]

    def list_commands(self, event: HookEvent, tool_name: ToolName) -> Iterator[DeclaredCommand]:
        for group in self.hooks[event]:
            if tool_name in group.matcher.split('|'):
                yield from group.hooks


class ToolInput(msgspec.Struct, frozen=True, kw_only=True, omit_defaults=True):
    file_path: str
    content: str = ''
    old_string: str = ''
    new_string: str = ''


class HookPayload(msgspec.Struct, frozen=True, kw_only=True):
    tool_name: ToolName
    tool_input: ToolInput
    cwd: str


class SpecificOutput(msgspec.Struct, frozen=True, kw_only=True, rename='camel'):
    additional_context: str | None = None
    permission_decision: str | None = None


class HookReply(msgspec.Struct, frozen=True, kw_only=True, rename='camel'):
    hook_specific_output: SpecificOutput = msgspec.field(default_factory=SpecificOutput)


@dataclass(slots=True, kw_only=True, frozen=True)
class HookHarness:
    project: Path

    @property
    def settings(self) -> ProjectSettings:
        document = self.project.joinpath('.claude', 'settings.json').read_bytes()
        return msgspec.json.decode(document, type=ProjectSettings)

    def get_only_command(self, event: HookEvent, tool_name: ToolName) -> DeclaredCommand:
        (command,) = self.settings.list_commands(event, tool_name)
        return command

    async def invoke(self, words: tuple[str, ...], payload: HookPayload) -> str:
        process = await asyncio.create_subprocess_exec(
            *words,
            cwd=self.project,
            env={**os.environ, 'CLAUDE_PROJECT_DIR': str(self.project)},
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        output, _ = await process.communicate(msgspec.json.encode(payload))
        return output.decode()

    def run_hook(
        self, event: HookEvent, tool_name: ToolName, tool_input: ToolInput
    ) -> SpecificOutput:
        words = self.get_only_command(event, tool_name).expand_words(self.project)
        payload = HookPayload(tool_name=tool_name, tool_input=tool_input, cwd=str(self.project))
        output = asyncio.run(self.invoke(words, payload))
        return msgspec.json.decode(output or '{}', type=HookReply).hook_specific_output


@dataclass(slots=True, kw_only=True, frozen=True)
class DiagnoseCase:
    filename: str
    source: str
    reported: tuple[str, ...]


@pytest.fixture(scope='module')
def harness(pytestconfig: pytest.Config) -> HookHarness:
    return HookHarness(project=pytestconfig.rootpath)


def write_module(folder: str, filename: str, source: str) -> Path:
    path = Path(folder, filename)
    path.write_text(source, encoding='utf-8')
    return path


@pytest.mark.integration
class TestShippedHooks:
    @pytest.fixture
    def module(self, tmp_path: Path) -> Path:
        return write_module(str(tmp_path), 'module.py', 'x=1\n')

    @pytest.fixture
    def project_module(self, harness: HookHarness) -> Iterator[Path]:
        with TemporaryDirectory(dir=harness.project) as folder:
            yield write_module(folder, 'module.py', 'x=1\n')

    def test_write_hooks_start_the_shipped_launcher(self, harness: HookHarness) -> None:
        asking = harness.get_only_command('PreToolUse', 'Edit')
        formatting = harness.get_only_command('PostToolUse', 'Write')
        assert asking == DeclaredCommand(command=SHIPPED_LAUNCHER, args=('suppressions',))
        assert formatting == DeclaredCommand(command=SHIPPED_LAUNCHER, args=('format',))

    def test_written_python_file_is_formatted(
        self, harness: HookHarness, project_module: Path
    ) -> None:
        change = ToolInput(file_path=str(project_module))
        reply = harness.run_hook('PostToolUse', 'Write', change)
        assert reply.additional_context == 'This file was automatically formatted.'
        assert project_module.read_text(encoding='utf-8') == 'x = 1\n'

    def test_added_suppression_asks(self, harness: HookHarness, module: Path) -> None:
        change = ToolInput(file_path=str(module), old_string='x=1', new_string=SUPPRESSED_LINE)
        reply = harness.run_hook('PreToolUse', 'Edit', change)
        assert reply.permission_decision == 'ask'

    def test_plain_edit_does_not_ask(self, harness: HookHarness, module: Path) -> None:
        change = ToolInput(file_path=str(module), old_string='x=1', new_string='x = 2')
        assert harness.run_hook('PreToolUse', 'Edit', change) == SpecificOutput()


@pytest.mark.integration
class TestDiagnoseHook:
    candidates = ('unused-import', 'unsupported-operator')
    not_python = DiagnoseCase(filename='notes.md', source='import os\n', reported=())
    cases = st.sampled_from((
        DiagnoseCase(
            filename='broken.py',
            source='import os\n\n\ndef f(x: int) -> int:\n    return x + "a"\n',
            reported=candidates,
        ),
        DiagnoseCase(filename='clean.py', source='x = 1\n', reported=()),
        not_python,
    ))

    @contextmanager
    def open_inspected(self, case: DiagnoseCase) -> Generator[Path]:
        with TemporaryDirectory() as folder:
            yield write_module(folder, case.filename, case.source)

    def find_reported(self, reply: SpecificOutput) -> tuple[str, ...]:
        context = reply.additional_context or ''
        return tuple(code for code in self.candidates if code in context)

    @given(case=cases)
    @example(case=not_python).via('not-python')
    def test_reports_ruff_and_ty_findings(
        self, harness: HookHarness, *, case: DiagnoseCase
    ) -> None:
        with self.open_inspected(case) as inspected:
            reply = harness.run_hook('PostToolUse', 'Read', ToolInput(file_path=str(inspected)))
            assert self.find_reported(reply) == case.reported

    @given(case=cases)
    @example(case=not_python).via('not-python')
    def test_leaves_the_inspected_file_unchanged(
        self, harness: HookHarness, *, case: DiagnoseCase
    ) -> None:
        with self.open_inspected(case) as inspected:
            harness.run_hook('PostToolUse', 'Read', ToolInput(file_path=str(inspected)))
            assert inspected.read_text(encoding='utf-8') == case.source
