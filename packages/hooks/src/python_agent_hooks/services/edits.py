"""Describe the text a Write or Edit tool call would leave in a file."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from python_agent_hooks.schemas.payload import HookInput


@dataclass(slots=True, kw_only=True, frozen=True)
class TextChange:
    before: str
    after: str

    @property
    def before_lines(self) -> tuple[str, ...]:
        return tuple(map(str.strip, self.before.splitlines()))

    @property
    def after_lines(self) -> tuple[str, ...]:
        return tuple(map(str.strip, self.after.splitlines()))


def read_existing_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding='utf-8')
    except OSError, ValueError:
        return None


def describe_edit(text: str | None, hook_input: HookInput) -> TextChange:
    old, new = hook_input.old_string, hook_input.new_string
    if text is None or old not in text:
        return TextChange(before=old, after=new)

    count = -1 if hook_input.replace_all else 1
    return TextChange(before=text, after=text.replace(old, new, count))


async def describe_change(hook_input: HookInput) -> TextChange | None:
    if hook_input.tool_name not in ('Edit', 'Write'):
        return None

    text = await asyncio.to_thread(read_existing_text, Path(hook_input.file_path))
    if hook_input.tool_name == 'Edit':
        return describe_edit(text, hook_input)

    return TextChange(before=text or '', after=hook_input.content)
