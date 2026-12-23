"""Whether one release supports a target Python version, and its free-threaded build."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from packaging.specifiers import SpecifierSet

if TYPE_CHECKING:
    from python_upgrade.schemas.releases import Release, Target

type Support = Literal['yes', 'no', 'source only', 'unknown', 'no such build']


@dataclass(slots=True, kw_only=True, frozen=True)
class ReleasePolicy:
    release: Release
    target: Target

    @property
    def is_allowed(self) -> bool:
        minor = self.target.version.text
        allowed = SpecifierSet(self.release.requires_python)
        return any(map(allowed.contains, (f'{minor}.0', f'{minor}.99')))

    @property
    def has_wheel(self) -> bool:
        return self.release.has_wheel_for(self.target.tags)

    @property
    def support(self) -> Support:
        if not self.release.is_indexed:
            return 'unknown'

        if self.get_blocker():
            return 'no'

        return 'yes' if self.has_wheel else 'source only'

    @property
    def free_threaded_support(self) -> Support:
        if not self.target.has_free_threaded_build:
            return 'no such build'

        if not self.release.is_indexed:
            return 'unknown'

        return 'no' if self.get_free_threading_blocker() else 'yes'

    def get_blocker(self) -> str | None:
        if not self.release.is_indexed:
            return None

        version = self.target.version.text
        label = self.release.label
        if not self.is_allowed:
            return f'{label} declares requires-python {self.release.requires_python}'

        if not self.has_wheel and not self.release.has_source:
            return f'{label} has no wheel for {version} on this platform and no source release'

        return None

    def get_free_threading_blocker(self) -> str | None:
        label = self.release.label
        if not self.release.is_indexed:
            return f'{label} is not on the public index, so its support is unknown'

        if blocker := self.get_blocker():
            return blocker

        if self.release.has_wheel_for(self.target.free_threaded_tags):
            return None

        built_for = 'wheels for the normal build only' if self.has_wheel else 'no wheel'
        return f'{label} has {built_for}, none for {self.target.version.text}t'
