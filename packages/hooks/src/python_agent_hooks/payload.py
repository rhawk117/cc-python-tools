"""The JSON a hook reads and the two answers it can give."""

import json
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(slots=True, kw_only=True, frozen=True)
class HookInput:
    file_path: str = ''
    cwd: str = ''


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


type HookAnswer = ContextAnswer | AskAnswer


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

    file_path = tool_input.get('file_path', '')
    cwd = document.get('cwd', '')
    if not isinstance(file_path, str) or not isinstance(cwd, str):
        return None

    return HookInput(file_path=file_path, cwd=cwd)
