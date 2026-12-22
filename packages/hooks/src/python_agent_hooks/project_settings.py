"""Ask before an edit changes the dependencies or tool settings of a Python project."""

import asyncio
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_hooks.payload import AskAnswer
from python_agent_hooks.suppressions import describe_change, describe_edit, read_existing_text

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from python_agent_hooks.payload import HookAnswer, HookInput
    from python_agent_hooks.suppressions import TextChange

type SectionPath = tuple[str, ...]
type Facts = dict[SectionPath, object]

PYPROJECT_NAME = 'pyproject.toml'
SETTINGS_NAMES = ('ruff.toml', '.ruff.toml', 'ty.toml', 'pytest.toml')
WATCHED_NAMES = (PYPROJECT_NAME, *SETTINGS_NAMES)
PYPROJECT_SECTIONS: tuple[SectionPath, ...] = (
    ('project', 'dependencies'),
    ('project', 'optional-dependencies'),
    ('dependency-groups',),
    ('tool', 'uv'),
    ('tool', 'ruff'),
    ('tool', 'ty'),
    ('tool', 'pytest'),
)
WHOLE_FILE: tuple[SectionPath, ...] = ((),)


def load_document(text: str) -> Mapping[str, object] | None:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def flatten(path: SectionPath, value: object) -> Iterator[tuple[SectionPath, object]]:
    if not isinstance(value, dict):
        yield path, value
        return

    for key, child in value.items():
        yield from flatten((*path, str(key)), child)


def is_watched(path: SectionPath, sections: tuple[SectionPath, ...]) -> bool:
    return any(
        path[: len(section)] == section or section[: len(path)] == path for section in sections
    )


def select_facts(name: str, document: Mapping[str, object]) -> Facts:
    sections = PYPROJECT_SECTIONS if name == PYPROJECT_NAME else WHOLE_FILE
    return {path: value for path, value in flatten((), document) if is_watched(path, sections)}


def get_changed_keys(before: Facts, after: Facts) -> list[str]:
    paths = sorted(before.keys() | after.keys())
    return ['.'.join(path) for path in paths if before.get(path) != after.get(path)]


def describe_unparseable(name: str) -> str:
    return f'{name} cannot be parsed as TOML before or after this change'


def is_unreadable(path: Path) -> bool:
    return path.exists() and read_existing_text(path) is None


async def read_change(hook_input: HookInput) -> TextChange | None:
    if hook_input.tool_name == 'Write':
        return await describe_change(hook_input)

    text = await asyncio.to_thread(read_existing_text, Path(hook_input.file_path))
    if text is None or hook_input.old_string not in text:
        return None

    return describe_edit(text, hook_input)


@dataclass(slots=True, kw_only=True, frozen=True)
class SettingsPolicy:
    name: str
    change: TextChange

    def get_settings_issue(self) -> str | None:
        before = load_document(self.change.before)
        after = load_document(self.change.after)
        if before is None or after is None:
            return describe_unparseable(self.name)

        before_facts = select_facts(self.name, before)
        after_facts = select_facts(self.name, after)
        if changed := get_changed_keys(before_facts, after_facts):
            return f'This change alters the settings in {self.name}:\n' + '\n'.join(changed)

        return None


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectSettingsHandler:
    async def handle(self, hook_input: HookInput) -> HookAnswer | None:
        path = Path(hook_input.file_path)
        if path.name not in WATCHED_NAMES or hook_input.tool_name not in ('Edit', 'Write'):
            return None

        if await asyncio.to_thread(is_unreadable, path):
            return AskAnswer(reason=describe_unparseable(path.name))

        change = await read_change(hook_input)
        if change is None:
            return None

        if problem := SettingsPolicy(name=path.name, change=change).get_settings_issue():
            return AskAnswer(reason=problem)

        return None
