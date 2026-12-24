"""Pick the catalog entries a jump between two Python versions meets."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import msgspec

if TYPE_CHECKING:
    from collections.abc import Iterator

    from python_agent_tools_core.schemas.version import PythonVersion

    from python_upgrade.schemas.changes import ChangeCatalog, VersionChanges


@dataclass(slots=True, kw_only=True, frozen=True)
class VersionJump:
    since: PythonVersion
    target: PythonVersion

    @property
    def is_upgrade(self) -> bool:
        return self.target.minor > self.since.minor

    @property
    def versions(self) -> tuple[str, ...]:
        minors = range(self.since.minor + 1, self.target.minor + 1)
        return tuple(f'3.{minor}' for minor in minors)


@dataclass(slots=True, kw_only=True, frozen=True)
class JumpChanges:
    jump: VersionJump
    catalog: ChangeCatalog

    @property
    def covered(self) -> dict[str, VersionChanges]:
        known = self.catalog.versions
        return {version: known[version] for version in self.jump.versions if version in known}

    @property
    def uncovered(self) -> tuple[str, ...]:
        known = self.catalog.versions
        return tuple(version for version in self.jump.versions if version not in known)

    def render(self) -> Iterator[str]:
        if covered := self.covered:
            yield msgspec.yaml.encode({'versions': covered}).decode().rstrip()

        for version in self.uncovered:
            yield (
                f'NOT COVERED {version}: read'
                f' https://docs.python.org/{version}/whatsnew/{version}.html'
            )
