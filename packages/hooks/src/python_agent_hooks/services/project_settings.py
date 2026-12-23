"""Ask before an edit changes the dependencies or tool settings of a Python project."""

import asyncio
import configparser
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_tools_core.services.toolchain import CONFIG_FILES, PYPROJECT_NAME

from python_agent_hooks.schemas.payload import AskAnswer
from python_agent_hooks.services.edits import describe_change, describe_edit, read_existing_text

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

    from python_agent_hooks.schemas.payload import HookAnswer, HookInput
    from python_agent_hooks.services.edits import TextChange

type SectionPath = tuple[str, ...]
type Facts = dict[SectionPath, object]

SETTINGS_TOOLS = ('uv', 'ruff', 'ty', 'pytest')
SETTINGS_NAMES = tuple(name for tool in SETTINGS_TOOLS for name in CONFIG_FILES[tool])
INI_SUFFIX = '.ini'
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


def join_filled_lines(value: str) -> str:
    return '\n'.join(filter(None, value.splitlines()))


def keep_case(optionstr: str) -> str:
    return optionstr


def load_ini(text: str) -> Mapping[str, object] | None:
    parser = configparser.ConfigParser(interpolation=None, default_section='')
    parser.optionxform = keep_case
    try:
        parser.read_string(text)
    except configparser.Error:
        return None

    return {
        section: {key: join_filled_lines(value) for key, value in parser.items(section)}
        for section in parser.sections()
    }


def load_document(name: str, text: str) -> Mapping[str, object] | None:
    if name.endswith(INI_SUFFIX):
        return load_ini(text)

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
    syntax = 'INI' if name.endswith(INI_SUFFIX) else 'TOML'
    return f'{name} cannot be parsed as {syntax} before or after this change'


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
        before = load_document(self.name, self.change.before)
        after = load_document(self.name, self.change.after)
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
