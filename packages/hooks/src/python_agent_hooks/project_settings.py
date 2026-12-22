"""Ask before an edit changes the dependencies or tool settings of a Python project."""

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_hooks.payload import AskAnswer
from python_agent_hooks.suppressions import describe_change

if TYPE_CHECKING:
    from collections.abc import Iterator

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


def load_document(text: str) -> dict[str, object] | None:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return None


def flatten(path: SectionPath, value: object) -> Iterator[tuple[SectionPath, object]]:
    if not isinstance(value, dict):
        yield path, value
        return

    for key, child in value.items():
        yield from flatten((*path, key), child)


def is_watched(path: SectionPath, sections: tuple[SectionPath, ...]) -> bool:
    return any(
        path[: len(section)] == section or section[: len(path)] == path for section in sections
    )


def select_facts(name: str, document: dict[str, object]) -> Facts:
    sections = PYPROJECT_SECTIONS if name == PYPROJECT_NAME else WHOLE_FILE
    return {path: value for path, value in flatten((), document) if is_watched(path, sections)}


def get_changed_keys(before: Facts, after: Facts) -> list[str]:
    paths = sorted(before.keys() | after.keys())
    return ['.'.join(path) for path in paths if before.get(path) != after.get(path)]


@dataclass(slots=True, kw_only=True, frozen=True)
class SettingsPolicy:
    name: str
    change: TextChange

    def get_settings_issue(self) -> str | None:
        before = load_document(self.change.before)
        after = load_document(self.change.after)
        if before is None or after is None:
            return f'{self.name} cannot be parsed as TOML before or after this change'

        before_facts = select_facts(self.name, before)
        after_facts = select_facts(self.name, after)
        if changed := get_changed_keys(before_facts, after_facts):
            return f'This change alters the settings in {self.name}:\n' + '\n'.join(changed)

        return None


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectSettingsHandler:
    async def handle(self, hook_input: HookInput) -> HookAnswer | None:
        name = Path(hook_input.file_path).name
        if name not in WATCHED_NAMES:
            return None

        change = await describe_change(hook_input)
        if change is None:
            return None

        if problem := SettingsPolicy(name=name, change=change).get_settings_issue():
            return AskAnswer(reason=problem)

        return None
