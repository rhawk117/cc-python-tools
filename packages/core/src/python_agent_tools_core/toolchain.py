"""The toolchain a project folder has configured: whether it is a uv project, and the formatter, linter, type checker and test runner it names."""

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator

PYPROJECT_NAME = 'pyproject.toml'
UV_LOCK_NAME = 'uv.lock'
UV_SETTINGS_NAME = 'uv.toml'
UV_TABLE = 'uv'
DEPENDENCY_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*')
CONFIG_FILES: dict[str, tuple[str, ...]] = {
    'ruff': ('ruff.toml', '.ruff.toml'),
    'ty': ('ty.toml',),
    'pytest': ('pytest.toml', 'pytest.ini', '.pytest.ini'),
    'mypy': ('mypy.ini', '.mypy.ini'),
    'pyright': ('pyrightconfig.json',),
    'flake8': ('.flake8',),
    'pylint': ('.pylintrc', 'pylintrc'),
    'yapf': ('.style.yapf', '.yapf'),
}
FORMATTERS = ('ruff', 'black', 'yapf', 'autopep8')
LINTERS = ('ruff', 'flake8', 'pylint')
TYPE_CHECKERS = ('ty', 'mypy', 'pyright', 'basedpyright')
TEST_RUNNERS = ('pytest',)
TOOLS = frozenset(FORMATTERS + LINTERS + TYPE_CHECKERS + TEST_RUNNERS)


@dataclass(slots=True, kw_only=True, frozen=True)
class Toolchain:
    uv: bool
    formatters: tuple[str, ...]
    linters: tuple[str, ...]
    type_checkers: tuple[str, ...]
    test_runners: tuple[str, ...]


def read_toolchain(folder: Path) -> Toolchain:
    document = read_project_document(folder)
    tool = table_of(document, 'tool')
    configured = dependency_names(document) | frozenset(
        name for name in TOOLS if name in tool or has_config_file(folder, name)
    )
    return Toolchain(
        uv=is_uv_project(folder, tool),
        formatters=named(FORMATTERS, configured),
        linters=named(LINTERS, configured),
        type_checkers=named(TYPE_CHECKERS, configured),
        test_runners=named(TEST_RUNNERS, configured),
    )


def read_project_document(folder: Path) -> dict[str, Any]:
    try:
        return tomllib.loads((folder / PYPROJECT_NAME).read_text(encoding='utf-8'))
    except OSError, UnicodeDecodeError, tomllib.TOMLDecodeError:
        return {}


def table_of(document: dict[str, Any], key: str) -> dict[str, Any]:
    value = document.get(key)
    return value if isinstance(value, dict) else {}


def is_uv_project(folder: Path, tool: dict[str, Any]) -> bool:
    return (
        (folder / UV_LOCK_NAME).is_file()
        or (folder / UV_SETTINGS_NAME).is_file()
        or UV_TABLE in tool
    )


def has_config_file(folder: Path, tool: str) -> bool:
    return any((folder / name).is_file() for name in CONFIG_FILES.get(tool, ()))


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
        found = DEPENDENCY_NAME.match(spec) if isinstance(spec, str) else None
        if found is not None:
            yield found.group().lower().replace('_', '-').replace('.', '-')


def named(kind: tuple[str, ...], configured: frozenset[str]) -> tuple[str, ...]:
    return tuple(tool for tool in kind if tool in configured)
