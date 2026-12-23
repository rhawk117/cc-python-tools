"""The Protocols a compatibility check accepts: a package resolver and a package index."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Iterable

    from python_agent_tools_core.schemas.version import PythonVersion

    from python_upgrade.core.exception import UnresolvedPackagesError
    from python_upgrade.schemas.releases import Pin, Release


@runtime_checkable
class PackageResolver(Protocol):
    def resolve(self, version: PythonVersion) -> tuple[Pin, ...] | UnresolvedPackagesError: ...


@runtime_checkable
class ReleaseIndex(Protocol):
    def fetch_releases(self, pins: Iterable[Pin]) -> list[Release]: ...
