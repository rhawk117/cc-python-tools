"""Ask before an edit adds a lint or type suppression to a Python file."""

import asyncio
import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_hooks.payload import AskAnswer

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from python_agent_hooks.payload import HookAnswer, HookInput

type Suppression = tuple[str, str]


@dataclass(slots=True, kw_only=True, frozen=True)
class SuppressionOptions:
    python_suffixes: tuple[str, ...] = ('.py', '.pyi')
    suppression_pattern: str = (
        r'(?i)#\s*(?P<marker>(?:ruff:\s*)?noqa\b|(?:type|ty):\s*ignore\b)'
        r'(?P<codes>\s*:\s*(?:[A-Z]+\d+[,\s]*)+|\s*\[[^\]]*\])?'
    )

    def is_python_file(self, path: Path) -> bool:
        return path.suffix in self.python_suffixes

    def find_suppressions(self, line: str) -> Iterator[Suppression]:
        for found in re.finditer(self.suppression_pattern, line):
            marker = ''.join(found['marker'].split()).lower()
            codes = tuple(map(str, re.findall(r'[\w-]+', found['codes'] or ''))) or ('',)
            yield from ((marker, code) for code in codes)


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


@dataclass(slots=True, kw_only=True, frozen=True)
class SuppressionPolicy:
    change: TextChange
    options: SuppressionOptions = field(default_factory=SuppressionOptions)

    def count_suppressions(self, lines: Iterable[str]) -> Counter[Suppression]:
        found = map(self.options.find_suppressions, lines)
        return Counter(chain.from_iterable(found))

    def select_added_lines(
        self,
        lines: Iterable[str],
        missing: Counter[Suppression],
    ) -> Iterator[str]:
        for line in lines:
            found = Counter(self.options.find_suppressions(line))
            if found & missing:
                missing = missing - found
                yield line

    @property
    def added_suppressions(self) -> tuple[str, ...]:
        before = self.count_suppressions(self.change.before_lines)
        missing = self.count_suppressions(self.change.after_lines) - before
        old_lines = set(self.change.before_lines)
        new_lines_first = sorted(self.change.after_lines, key=old_lines.__contains__)
        return tuple(self.select_added_lines(new_lines_first, missing))

    def get_suppression_answer(self) -> AskAnswer | None:
        if added := self.added_suppressions:
            listed = '\n'.join(added)
            return AskAnswer(reason=f'This change adds lint or type suppressions:\n{listed}')

        return None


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
