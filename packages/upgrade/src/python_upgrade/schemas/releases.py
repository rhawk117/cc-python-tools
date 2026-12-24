"""Pinned packages, their releases on the index, and the Python version they are checked for."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from packaging.tags import Tag, compatible_tags, cpython_tags, platform_tags
from packaging.utils import InvalidWheelFilename, parse_wheel_filename

if TYPE_CHECKING:
    from collections.abc import Iterable

    from python_agent_tools_core.schemas.version import PythonVersion

FIRST_FREE_THREADED_MINOR = 13
SOURCE_SUFFIXES = ('.tar.gz', '.zip')

type Tags = frozenset[Tag]


@dataclass(slots=True, kw_only=True, frozen=True)
class Pin:
    name: str
    version: str
    is_public: bool = True


@dataclass(slots=True, kw_only=True, frozen=True)
class Target:
    version: PythonVersion
    platforms: tuple[str, ...]
    tags: Tags
    free_threaded_tags: Tags

    @property
    def has_free_threaded_build(self) -> bool:
        return self.version.minor >= FIRST_FREE_THREADED_MINOR


def list_tags(minor: int, abi: str, platforms: tuple[str, ...]) -> Tags:
    version = (3, minor)
    binary = cpython_tags(version, abis=[abi], platforms=platforms)
    portable = compatible_tags(version, interpreter=f'cp3{minor}', platforms=platforms)
    return frozenset(binary) | frozenset(portable)


def create_target(version: PythonVersion, platforms: Iterable[str] = ()) -> Target:
    chosen = tuple(platforms) or tuple(platform_tags())
    abi = f'cp3{version.minor}'
    return Target(
        version=version,
        platforms=chosen,
        tags=list_tags(version.minor, abi, chosen),
        free_threaded_tags=list_tags(version.minor, f'{abi}t', chosen),
    )


def read_wheel_tags(filename: str) -> Tags:
    try:
        _, _, _, tags = parse_wheel_filename(filename)
    except InvalidWheelFilename:
        return frozenset()

    return tags


@dataclass(slots=True, kw_only=True, frozen=True)
class Release:
    name: str
    version: str
    requires_python: str = ''
    filenames: tuple[str, ...] = ()
    free_threading: str = ''
    is_indexed: bool = True

    @property
    def label(self) -> str:
        return f'{self.name} {self.version}'

    @property
    def has_source(self) -> bool:
        return any(name.endswith(SOURCE_SUFFIXES) for name in self.filenames)

    def has_wheel_for(self, tags: Tags) -> bool:
        wheels = (name for name in self.filenames if name.endswith('.whl'))
        return any(not tags.isdisjoint(read_wheel_tags(name)) for name in wheels)
