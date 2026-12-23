"""Resolve a project's dependencies for one Python version with uv, without installing any."""

import asyncio
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from python_agent_tools_core.services.toolchain import (
    PYPROJECT_NAME,
    UV_LOCK_NAME,
    read_project_document,
    read_toml,
    table_of,
)

from python_upgrade.core.exception import (
    MissingDependencyFileError,
    UnresolvedPackagesError,
    UvNotFoundError,
    UvTimeoutError,
)
from python_upgrade.schemas.releases import Pin

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_agent_tools_core.schemas.version import PythonVersion

PUBLIC_INDEX = 'https://pypi.org/'
REMOTE_SOURCES = frozenset({'vcs', 'archive'})
COMPILE_OPTIONS = (
    *('--format', 'pylock.toml', '--color', 'never'),
    *('--no-header', '--quiet', '--no-python-downloads'),
)


@dataclass(slots=True, kw_only=True, frozen=True)
class Completed:
    exit_code: int | None
    output: str
    errors: str


async def execute(command: tuple[str, ...], timeout_seconds: float) -> Completed:
    process = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        async with asyncio.timeout(timeout_seconds):
            output, errors = await process.communicate()
    except TimeoutError as error:
        process.kill()
        await process.wait()
        raise UvTimeoutError(seconds=timeout_seconds) from error

    return Completed(exit_code=process.returncode, output=output.decode(), errors=errors.decode())


def find_dependency_files(folder: Path) -> tuple[Path, ...] | MissingDependencyFileError:
    manifest = folder.joinpath(PYPROJECT_NAME)
    if not manifest.is_file():
        found = tuple(sorted(folder.glob('requirements*.txt')))
        return found or MissingDependencyFileError(folder=folder)

    uv_table = table_of(table_of(read_project_document(folder), 'tool'), 'uv')
    patterns = table_of(uv_table, 'workspace').get('members', [])
    members = sorted({member for pattern in patterns for member in folder.glob(pattern)})
    manifests = (member.joinpath(PYPROJECT_NAME) for member in members)
    return (manifest, *filter(Path.is_file, manifests))


def read_locked_versions(folder: Path) -> dict[str, str]:
    entries = read_toml(folder.joinpath(UV_LOCK_NAME)).get('package', [])
    return {entry['name']: entry['version'] for entry in entries if 'version' in entry}


def create_pin(entry: dict[str, Any]) -> Pin:
    is_from_index = REMOTE_SOURCES.isdisjoint(entry)
    return Pin(
        name=entry['name'],
        version=entry.get('version', 'of unknown version'),
        is_public=is_from_index and entry.get('index', PUBLIC_INDEX).startswith(PUBLIC_INDEX),
    )


def list_dependency_options(files: tuple[Path, ...]) -> Iterator[str]:
    documents = {file: read_toml(file) for file in files if file.name == PYPROJECT_NAME}
    for file, document in documents.items():
        for group in table_of(document, 'dependency-groups'):
            yield from ('--group', f'{file}:{group}')

    projects = (table_of(document, 'project') for document in documents.values())
    if any(table_of(project, 'optional-dependencies') for project in projects):
        yield '--all-extras'


@dataclass(slots=True, kw_only=True, frozen=True)
class UvResolver:
    files: tuple[Path, ...]
    program: str = 'uv'
    timeout_seconds: float = 300.0

    def resolve(self, version: PythonVersion) -> tuple[Pin, ...] | UnresolvedPackagesError:
        command = (
            *(self.program, 'pip', 'compile', *map(str, self.files)),
            *list_dependency_options(self.files),
            *('--python-version', version.text, *COMPILE_OPTIONS),
        )
        try:
            completed = asyncio.run(execute(command, self.timeout_seconds))
        except FileNotFoundError as error:
            raise UvNotFoundError(program=self.program) from error

        if completed.exit_code:
            return UnresolvedPackagesError(version=version.text, output=completed.errors)

        entries = tomllib.loads(completed.output).get('packages', [])
        return tuple(create_pin(entry) for entry in entries if 'directory' not in entry)
