"""Ask before an edit adds a lint or type suppression to a Python file."""

import re
from collections import Counter
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_hooks.schemas.payload import AskAnswer
from python_agent_hooks.services.edits import describe_change

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from python_agent_hooks.schemas.payload import HookAnswer, HookInput
    from python_agent_hooks.services.edits import TextChange

type Suppression = tuple[str, str]

CODE = r'\w[\w-]*(?::\w[\w-]*)*'
BRACKET_CODES = r'\s*\[[^\]]*\]'
MYPY_FLAG = r'[\w-]+(?:\s*=\s*(?:"[^"]*"|[\w.-]+))?'
MYPY_DISABLING = r'(?:disable-error-code\s*=\s*(?:"[^"]*"|[\w:-]+)|ignore-errors\b)'
PYRIGHT_SETTING = r'\w+(?:\s*=\s*\w+)?'
PYRIGHT_DISABLING = r'(?:basic\b|\w+\s*=\s*(?:false|none)\b)'


@dataclass(slots=True, kw_only=True, frozen=True)
class SuppressionForm:
    pattern: str
    item_pattern: str = f'({CODE})'

    def find_codes(self, text: str) -> Iterator[str]:
        for item in re.finditer(self.item_pattern, text, re.IGNORECASE):
            named = ' '.join(filter(None, item.groups()))
            yield from map(str, re.findall(CODE, named))

    def find_suppressions(self, line: str) -> Iterator[Suppression]:
        for found in re.finditer(self.pattern, line, re.IGNORECASE):
            marker = ''.join(found['marker'].split()).lower()
            codes = tuple(self.find_codes(found['codes'] or '')) or ('',)
            yield from ((marker, code) for code in codes)


SUPPRESSION_FORMS = (
    SuppressionForm(
        pattern=(
            r'#\s*(?P<marker>(?:(?:ruff|flake8):\s*)?noqa\b)'
            r'(?P<codes>\s*:\s*(?:[A-Z]+\d+[,\s]*)+)?'
        ),
    ),
    SuppressionForm(
        pattern=rf'#\s*(?P<marker>(?:type|ty|pyright|mypy):\s*ignore\b(?!-errors))(?P<codes>{BRACKET_CODES})?',
    ),
    SuppressionForm(
        pattern=(
            r'#\s*(?P<marker>ruff:\s*(?:ignore|disable|file-ignore))'
            rf'(?P<codes>{BRACKET_CODES})'
        ),
    ),
    SuppressionForm(
        pattern=(
            r'#\s*(?P<marker>pylint:\s*(?:disable(?:-next)?(?=\s*=)|skip-file\b))'
            r'(?P<codes>\s*=\s*[\w-]+(?:\s*,\s*[\w-]+)*)?'
        ),
    ),
    SuppressionForm(
        pattern=(
            r'#\s*(?P<marker>pyright:)'
            rf'(?P<codes>(?:\s*{PYRIGHT_SETTING}\s*,)*\s*{PYRIGHT_DISABLING}'
            rf'(?:\s*,\s*{PYRIGHT_SETTING})*)'
        ),
        item_pattern=r'\b(basic)\b|(\w+)\s*=\s*(?:false|none)\b',
    ),
    SuppressionForm(
        pattern=(
            r'#\s*(?P<marker>mypy:)'
            rf'(?P<codes>(?:\s*{MYPY_FLAG}\s*,)*\s*{MYPY_DISABLING}'
            rf'(?:\s*,\s*{MYPY_FLAG})*)'
        ),
        item_pattern=r'disable-error-code\s*=\s*(?:"([^"]*)"|([\w:-]+))|(ignore-errors)\b',
    ),
)


@dataclass(slots=True, kw_only=True, frozen=True)
class SuppressionOptions:
    python_suffixes: tuple[str, ...] = ('.py', '.pyi')
    forms: tuple[SuppressionForm, ...] = SUPPRESSION_FORMS

    def is_python_file(self, path: Path) -> bool:
        return path.suffix in self.python_suffixes

    def find_suppressions(self, line: str) -> Iterator[Suppression]:
        for form in self.forms:
            yield from form.find_suppressions(line)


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
