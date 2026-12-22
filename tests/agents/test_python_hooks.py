"""The hooks .claude/settings.json starts in this repository, driven as Claude Code drives them."""

import asyncio
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Literal

import msgspec
import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator

    from _pytest.mark import ParameterSet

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
    name: str
    filename: str
    source: str
    reported: tuple[str, ...]
    marks: tuple[pytest.MarkDecorator, ...] = ()

    @property
    def param(self) -> ParameterSet:
        return pytest.param(self, id=self.name, marks=self.marks)


def diagnose_hook_cases() -> pytest.MarkDecorator:
    broken = DiagnoseCase(
        name='lint-and-type-errors',
        filename='broken.py',
        source='import os\n\n\ndef f(x: int) -> int:\n    return x + "a"\n',
        reported=('unused-import', 'unsupported-operator'),
    )
    clean = DiagnoseCase(name='clean', filename='clean.py', source='x = 1\n', reported=())
    not_python = DiagnoseCase(
        name='not-python', filename='notes.md', source='import os\n', reported=()
    )
    return pytest.mark.parametrize('case', [broken.param, clean.param, not_python.param])


@pytest.fixture
def harness(pytestconfig: pytest.Config) -> HookHarness:
    return HookHarness(project=pytestconfig.rootpath)


@pytest.mark.integration
class TestShippedHooks:
    @pytest.fixture
    def module(self, tmp_path: Path) -> Path:
        path = tmp_path.joinpath('module.py')
        path.write_text('x=1\n', encoding='utf-8')
        return path

    def test_write_hooks_start_the_shipped_launcher(self, harness: HookHarness) -> None:
        asking = harness.get_only_command('PreToolUse', 'Edit')
        formatting = harness.get_only_command('PostToolUse', 'Write')
        assert asking == DeclaredCommand(command=SHIPPED_LAUNCHER, args=('suppressions',))
        assert formatting == DeclaredCommand(command=SHIPPED_LAUNCHER, args=('format',))

    def test_written_python_file_is_formatted(self, harness: HookHarness) -> None:
        with TemporaryDirectory(dir=harness.project) as folder:
            module = Path(folder, 'module.py')
            module.write_text('x=1\n', encoding='utf-8')
            reply = harness.run_hook('PostToolUse', 'Write', ToolInput(file_path=str(module)))
            assert reply.additional_context == 'This file was automatically formatted.'
            assert module.read_text(encoding='utf-8') == 'x = 1\n'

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

    @pytest.fixture
    def inspected(self, case: DiagnoseCase, tmp_path: Path) -> Path:
        path = tmp_path.joinpath(case.filename)
        path.write_text(case.source, encoding='utf-8')
        return path

    def find_reported(self, reply: SpecificOutput) -> tuple[str, ...]:
        context = reply.additional_context or ''
        return tuple(code for code in self.candidates if code in context)

    @diagnose_hook_cases()
    def test_reports_ruff_and_ty_findings(
        self, harness: HookHarness, inspected: Path, case: DiagnoseCase
    ) -> None:
        reply = harness.run_hook('PostToolUse', 'Read', ToolInput(file_path=str(inspected)))
        assert self.find_reported(reply) == case.reported

    @diagnose_hook_cases()
    def test_leaves_the_inspected_file_unchanged(
        self, harness: HookHarness, inspected: Path, case: DiagnoseCase
    ) -> None:
        harness.run_hook('PostToolUse', 'Read', ToolInput(file_path=str(inspected)))
        assert inspected.read_text(encoding='utf-8') == case.source
