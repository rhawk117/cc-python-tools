"""The JSON a hook reads and the answers it can give."""

import json
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

TOOL_TEXT_FIELDS = ('file_path', 'command', 'content', 'old_string', 'new_string')


@dataclass(slots=True, kw_only=True, frozen=True)
class HookInput:
    tool_name: str = ''
    file_path: str = ''
    cwd: str = ''
    command: str = ''
    content: str = ''
    old_string: str = ''
    new_string: str = ''
    replace_all: bool = False


@dataclass(slots=True, kw_only=True, frozen=True)
class ContextAnswer:
    additional_context: str

    @property
    def document(self) -> dict[str, dict[str, str]]:
        output = {
            'hookEventName': 'PostToolUse',
            'additionalContext': self.additional_context,
        }
        return {'hookSpecificOutput': output}


@dataclass(slots=True, kw_only=True, frozen=True)
class NoteAnswer:
    additional_context: str

    @property
    def document(self) -> dict[str, dict[str, str]]:
        output = {
            'hookEventName': 'PreToolUse',
            'additionalContext': self.additional_context,
        }
        return {'hookSpecificOutput': output}


@dataclass(slots=True, kw_only=True, frozen=True)
class AskAnswer:
    reason: str

    @property
    def document(self) -> dict[str, dict[str, str]]:
        output = {
            'hookEventName': 'PreToolUse',
            'permissionDecision': 'ask',
            'permissionDecisionReason': self.reason,
        }
        return {'hookSpecificOutput': output}


type HookAnswer = ContextAnswer | NoteAnswer | AskAnswer


@runtime_checkable
class HookHandler(Protocol):
    async def handle(self, hook_input: HookInput) -> HookAnswer | None: ...


def parse_hook_input(payload: bytes) -> HookInput | None:
    try:
        document = json.loads(payload)
    except ValueError:
        return None

    if not isinstance(document, dict):
        return None

    tool_input = document.get('tool_input')
    if not isinstance(tool_input, dict):
        return None

    tool_name = document.get('tool_name', '')
    cwd = document.get('cwd', '')
    replace_all = tool_input.get('replace_all', False)
    texts = {name: tool_input.get(name, '') for name in TOOL_TEXT_FIELDS}

    if not all(isinstance(text, str) for text in (tool_name, cwd, *texts.values())):
        return None

    if not isinstance(replace_all, bool):
        return None

    return HookInput(
        tool_name=tool_name,
        cwd=cwd,
        replace_all=replace_all,
        file_path=texts['file_path'],
        command=texts['command'],
        content=texts['content'],
        old_string=texts['old_string'],
        new_string=texts['new_string'],
    )
