"""Ask before a Bash command changes uv dependencies, and note bare python in uv projects."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from python_agent_tools_core.services.toolchain import read_toolchain

from python_agent_hooks.schemas.payload import AskAnswer, ContextAnswer
from python_agent_hooks.services.shell_parsing import parse_shell_commands

if TYPE_CHECKING:
    from pathlib import Path

    from python_agent_hooks.schemas.payload import HookAnswer, HookInput
    from python_agent_hooks.services.shell_parsing import SimpleCommand

PYTHON_NAME = re.compile(r'python(\d+(\.\d+)?t?)?')
UV_VALUE_OPTIONS = frozenset({
    '--allow-insecure-host',
    '--cache-dir',
    '--color',
    '--config-file',
    '--directory',
    '--project',
    '--python',
    '--python-preference',
    '-p',
})
DEPENDENCY_SUBCOMMANDS = frozenset({'add', 'remove'})
ASK_REASON = (
    'uv add and uv remove change the dependencies of this project. '
    'Ask the user before running them.'
)
NOTE_TEXT = 'This is a uv project: run Python as `uv run python`, not bare `python`.'


def uv_subcommand(args: SimpleCommand) -> str | None:
    previous = ('', *args)
    candidates = (
        word
        for word, before in zip(args, previous, strict=False)
        if not word.startswith('-') and before not in UV_VALUE_OPTIONS
    )
    return next(candidates, None)


def is_dependency_change(command: SimpleCommand) -> bool:
    program = PurePosixPath(command[0]).name
    return program == 'uv' and uv_subcommand(command[1:]) in DEPENDENCY_SUBCOMMANDS


def is_bare_python(command: SimpleCommand) -> bool:
    return PYTHON_NAME.fullmatch(command[0]) is not None


@dataclass(slots=True, kw_only=True, frozen=True)
class ShellHandler:
    project_dir: Path

    async def handle(self, hook_input: HookInput) -> HookAnswer | None:
        if hook_input.tool_name != 'Bash':
            return None

        commands = parse_shell_commands(hook_input.command)
        if any(map(is_dependency_change, commands)):
            return AskAnswer(reason=ASK_REASON)

        if any(map(is_bare_python, commands)) and read_toolchain(self.project_dir).uv:
            return ContextAnswer(event='PreToolUse', additional_context=NOTE_TEXT)

        return None
