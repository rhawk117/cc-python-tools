"""Whether a folder is a uv project, and which format, lint, type and test tools it names."""

import tomllib
from contextlib import suppress
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Literal

from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

PYPROJECT_NAME = 'pyproject.toml'
UV_LOCK_NAME = 'uv.lock'
UV_SETTINGS_NAME = 'uv.toml'
UV_TABLE = 'uv'

type ToolName = Literal[
    'ruff',
    'black',
    'yapf',
    'autopep8',
    'flake8',
    'pylint',
    'ty',
    'mypy',
    'pyright',
    'basedpyright',
    'pytest',
]

CONFIG_FILES = MappingProxyType({
    'uv': (UV_SETTINGS_NAME,),
    'ruff': ('ruff.toml', '.ruff.toml'),
    'ty': ('ty.toml',),
    'pytest': ('pytest.toml', '.pytest.toml', 'pytest.ini', '.pytest.ini'),
    'mypy': ('mypy.ini', '.mypy.ini'),
    'pyright': ('pyrightconfig.json',),
    'flake8': ('.flake8',),
    'pylint': ('pylintrc', '.pylintrc', 'pylintrc.toml', '.pylintrc.toml'),
    'yapf': ('.style.yapf',),
})
FORMATTERS: tuple[ToolName, ...] = ('ruff', 'black', 'yapf', 'autopep8')
LINTERS: tuple[ToolName, ...] = ('ruff', 'flake8', 'pylint')
TYPE_CHECKERS: tuple[ToolName, ...] = ('ty', 'mypy', 'pyright', 'basedpyright')
TEST_RUNNERS: tuple[ToolName, ...] = ('pytest',)
TOOLS = frozenset(FORMATTERS + LINTERS + TYPE_CHECKERS + TEST_RUNNERS)


@dataclass(slots=True, kw_only=True, frozen=True)
class Toolchain:
    uv: bool
    formatters: tuple[ToolName, ...]
    linters: tuple[ToolName, ...]
    type_checkers: tuple[ToolName, ...]
    test_runners: tuple[ToolName, ...]


def read_toolchain(folder: Path) -> Toolchain:
    document = read_project_document(folder)
    tool = table_of(document, 'tool')
    configured = dependency_names(document) | frozenset(
        name for name in TOOLS if name in tool or has_config_file(folder, name)
    )
    return Toolchain(
        uv=is_uv_project(folder, tool),
        formatters=formatters_in_use(folder, document, configured),
        linters=named(LINTERS, configured),
        type_checkers=named(TYPE_CHECKERS, configured),
        test_runners=named(TEST_RUNNERS, configured),
    )


def formatters_in_use(
    folder: Path, document: dict[str, Any], configured: frozenset[str]
) -> tuple[ToolName, ...]:
    formatters = named(FORMATTERS, configured)
    others = tuple(tool for tool in formatters if tool != 'ruff')
    if others and not has_ruff_format_table(folder, document):
        return others
    return formatters


def has_ruff_format_table(folder: Path, document: dict[str, Any]) -> bool:
    if 'format' in table_of(table_of(document, 'tool'), 'ruff'):
        return True
    return any('format' in read_toml(folder.joinpath(name)) for name in CONFIG_FILES['ruff'])


def read_project_document(folder: Path) -> dict[str, Any]:
    return read_toml(folder.joinpath(PYPROJECT_NAME))


def read_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(path.read_text(encoding='utf-8'))
    except OSError, UnicodeDecodeError, tomllib.TOMLDecodeError:
        return {}


def table_of(document: dict[str, Any], key: str) -> dict[str, Any]:
    value = document.get(key)
    if isinstance(value, dict):
        return value

    return {}


def is_uv_project(folder: Path, tool: dict[str, Any]) -> bool:
    return (
        folder.joinpath(UV_LOCK_NAME).is_file()
        or folder.joinpath(UV_SETTINGS_NAME).is_file()
        or UV_TABLE in tool
    )


def has_config_file(folder: Path, tool: str) -> bool:
    return any(folder.joinpath(name).is_file() for name in CONFIG_FILES.get(tool, ()))


def dependency_names(document: dict[str, Any]) -> frozenset[str]:
    project = table_of(document, 'project')
    spec_lists = [
        project.get('dependencies'),
        *table_of(project, 'optional-dependencies').values(),
        *table_of(document, 'dependency-groups').values(),
    ]
    return frozenset(name for specs in spec_lists for name in dependency_names_in(specs))


def dependency_names_in(specs: object) -> Iterator[str]:
    if not isinstance(specs, list):
        return

    for spec in specs:
        if isinstance(spec, str):
            with suppress(InvalidRequirement):
                yield canonicalize_name(Requirement(spec).name)


def named(kind: tuple[ToolName, ...], configured: frozenset[str]) -> tuple[ToolName, ...]:
    return tuple(tool for tool in kind if tool in configured)
