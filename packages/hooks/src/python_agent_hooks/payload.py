"""The JSON a hook reads and the answers it can give."""

import json
from dataclasses import dataclass
from typing import Literal, Protocol, runtime_checkable

TOOL_TEXT_FIELDS = ('file_path', 'command', 'content', 'old_string', 'new_string')

type ContextEvent = Literal['PreToolUse', 'PostToolUse']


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
    event: ContextEvent
    additional_context: str

    @property
    def document(self) -> dict[str, dict[str, str]]:
        output = {
            'hookEventName': self.event,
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


def read_texts(source: dict[object, object], names: tuple[str, ...]) -> dict[str, str] | None:
    texts = {name: text for name in names if isinstance(text := source.get(name, ''), str)}
    if len(texts) != len(names):
        return None

    return texts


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

    envelope = read_texts(document, ('tool_name', 'cwd'))
    texts = read_texts(tool_input, TOOL_TEXT_FIELDS)
    replace_all = tool_input.get('replace_all', False)
    if envelope is None or texts is None or not isinstance(replace_all, bool):
        return None

    return HookInput(**envelope, **texts, replace_all=replace_all)
