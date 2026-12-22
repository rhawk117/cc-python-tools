"""Ask before an edit adds a lint or type suppression to a Python file."""

import asyncio
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_hooks.payload import AskAnswer

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_agent_hooks.payload import HookAnswer, HookInput


@dataclass(slots=True, kw_only=True, frozen=True)
class SuppressionOptions:
    python_suffixes: tuple[str, ...] = ('.py', '.pyi')
    suppression_pattern: str = r'(?i)#\s*(?:ruff:\s*)?noqa\b|#\s*(?:type|ty):\s*ignore\b'

    def is_python_file(self, path: Path) -> bool:
        return path.suffix in self.python_suffixes

    def is_suppressed(self, line: str) -> bool:
        return bool(re.search(self.suppression_pattern, line))


@dataclass(slots=True, kw_only=True, frozen=True)
class TextChange:
    before: str
    after: str


@dataclass(slots=True, kw_only=True, frozen=True)
class SuppressionPolicy:
    change: TextChange
    options: SuppressionOptions = field(default_factory=SuppressionOptions)

    def select_suppressed_lines(self, text: str) -> Iterator[str]:
        lines = map(str.strip, text.splitlines())
        return filter(self.options.is_suppressed, lines)

    @property
    def added_suppressions(self) -> tuple[str, ...]:
        before = Counter(self.select_suppressed_lines(self.change.before))
        after = Counter(self.select_suppressed_lines(self.change.after))
        return tuple((after - before).elements())

    def get_suppression_answer(self) -> AskAnswer | None:
        if added := self.added_suppressions:
            listed = '\n'.join(added)
            return AskAnswer(reason=f'This change adds lint or type suppressions:\n{listed}')

        return None


def read_existing_text(path: Path) -> str:
    if not path.exists():
        return ''

    return path.read_text(encoding='utf-8')


async def describe_change(hook_input: HookInput) -> TextChange | None:
    if hook_input.tool_name == 'Edit':
        return TextChange(before=hook_input.old_string, after=hook_input.new_string)

    if hook_input.tool_name != 'Write':
        return None

    before = await asyncio.to_thread(read_existing_text, Path(hook_input.file_path))
    return TextChange(before=before, after=hook_input.content)


@dataclass(slots=True, kw_only=True, frozen=True)
class SuppressionHandler:
    options: SuppressionOptions = field(default_factory=SuppressionOptions)

    async def handle(self, hook_input: HookInput) -> HookAnswer | None:
        if not self.options.is_python_file(Path(hook_input.file_path)):
            return None

        change = await describe_change(hook_input)
        if change is None:
            return None

        policy = SuppressionPolicy(change=change, options=self.options)
        return policy.get_suppression_answer()
