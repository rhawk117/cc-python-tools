"""A package resolver and a release index held in memory."""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from python_upgrade.core.exception import UnresolvedPackagesError
from python_upgrade.schemas.releases import Release

if TYPE_CHECKING:
    from collections.abc import Iterable

    from python_agent_tools_core.schemas.version import PythonVersion

    from python_upgrade.schemas.releases import Pin


@dataclass(slots=True, kw_only=True, frozen=True)
class MemoryResolver:
    pins: tuple[Pin, ...] = ()
    unresolved_minors: frozenset[int] = frozenset()

    def resolve(self, version: PythonVersion) -> tuple[Pin, ...] | UnresolvedPackagesError:
        if version.minor in self.unresolved_minors:
            return UnresolvedPackagesError(version=version.text, output='no version of it')

        return self.pins


@dataclass(slots=True, kw_only=True, frozen=True)
class MemoryIndex:
    releases: dict[Pin, Release] = field(default_factory=dict)

    def fetch_release(self, pin: Pin) -> Release:
        unknown = Release(name=pin.name, version=pin.version, is_indexed=False)
        return self.releases.get(pin, unknown)

    def fetch_releases(self, pins: Iterable[Pin]) -> list[Release]:
        return list(map(self.fetch_release, pins))
