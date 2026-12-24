"""Check every package a project resolves to against a target Python version."""

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from python_agent_tools_core.schemas.version import PythonVersion

from python_upgrade.core.exception import UnresolvedPackagesError
from python_upgrade.schemas.releases import create_target
from python_upgrade.services.support import ReleasePolicy

if TYPE_CHECKING:
    from collections.abc import Iterable

    from python_upgrade.core.interfaces import PackageResolver, ReleaseIndex
    from python_upgrade.schemas.releases import Pin, Target


@dataclass(slots=True, kw_only=True, frozen=True)
class CheckedPackage:
    policy: ReleasePolicy
    locked: ReleasePolicy | None = None

    @property
    def locked_version(self) -> str:
        policy = self.locked or self.policy
        return policy.release.version

    def get_update(self) -> str | None:
        if self.locked is None or self.locked.support == 'yes' or self.policy.support != 'yes':
            return None

        version = self.policy.target.version.text
        before, after = self.locked.release.label, self.policy.release.label
        return f'{before} does not support {version}, {after} does'


type CheckedPackages = tuple[CheckedPackage, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class CompatibilityCheck:
    resolver: PackageResolver
    index: ReleaseIndex
    locked_versions: dict[str, str] = field(default_factory=dict)

    def judge(self, pins: Iterable[Pin], target: Target) -> list[ReleasePolicy]:
        releases = self.index.fetch_releases(pins)
        return [ReleasePolicy(release=release, target=target) for release in releases]

    def list_moved_pins(self, pins: Iterable[Pin]) -> list[Pin]:
        locked = (
            replace(pin, version=self.locked_versions.get(pin.name, pin.version)) for pin in pins
        )
        return [before for before, pin in zip(locked, pins, strict=True) if before != pin]

    def check(self, target: Target) -> CheckedPackages | UnresolvedPackagesError:
        pins = self.resolver.resolve(target.version)
        if isinstance(pins, UnresolvedPackagesError):
            return pins

        moved = self.judge(self.list_moved_pins(pins), target)
        locked = {policy.release.name: policy for policy in moved}
        return tuple(
            CheckedPackage(policy=policy, locked=locked.get(policy.release.name))
            for policy in self.judge(pins, target)
        )

    def allows(self, target: Target) -> bool:
        pins = self.resolver.resolve(target.version)
        if isinstance(pins, UnresolvedPackagesError):
            return False

        return not any(policy.get_blocker() for policy in self.judge(pins, target))

    def find_highest_allowed(self, target: Target, floor: PythonVersion) -> PythonVersion | None:
        minors = reversed(range(floor.minor, target.version.minor))
        versions = (PythonVersion(text=f'3.{minor}') for minor in minors)
        candidates = (create_target(version, target.platforms) for version in versions)
        highest = next(filter(self.allows, candidates), None)
        return highest.version if highest else None
