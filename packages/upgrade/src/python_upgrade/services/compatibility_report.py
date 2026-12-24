"""Print checked packages as a Markdown table, then what stands in the way of the target."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from python_upgrade.schemas.releases import Target
    from python_upgrade.services.compatibility import CheckedPackage, CheckedPackages
    from python_upgrade.services.support import ReleasePolicy


def render_row(cells: Iterable[str]) -> str:
    return f'| {" | ".join(cells)} |'


def render_package(package: CheckedPackage) -> str:
    policy = package.policy
    release = policy.release
    return render_row((
        release.name,
        package.locked_version,
        release.version,
        release.requires_python or 'any',
        policy.support,
        policy.free_threaded_support,
        release.free_threading or 'not stated',
    ))


def render_section(title: str, lines: Iterable[str | None]) -> Iterator[str]:
    if found := [f'- {line}' for line in lines if line]:
        yield from ('', f'{title}:', *found)


@dataclass(slots=True, kw_only=True, frozen=True)
class CompatibilityReport:
    packages: CheckedPackages
    target: Target

    @property
    def policies(self) -> list[ReleasePolicy]:
        return [package.policy for package in self.packages]

    @property
    def is_blocked(self) -> bool:
        return any(policy.get_blocker() for policy in self.policies)

    @property
    def is_supported(self) -> bool:
        return all(policy.support == 'yes' for policy in self.policies)

    def list_labels(self, support: str) -> list[str]:
        return [policy.release.label for policy in self.policies if policy.support == support]

    def render_table(self) -> Iterator[str]:
        version = self.target.version.text
        titles = (
            *('Package', 'Now', f'On {version}', 'Requires-Python'),
            *(version, f'{version}t', 'States free-threading'),
        )
        yield render_row(titles)
        yield render_row('---' for _ in titles)
        yield from map(render_package, self.packages)

    def render_findings(self) -> Iterator[str]:
        yield from render_section('Blocked', (item.get_blocker() for item in self.policies))
        yield from render_section(
            'Built from source, so installing needs a compiler and can fail',
            self.list_labels('source only'),
        )
        yield from render_section(
            'Not on the public index, so check by hand', self.list_labels('unknown')
        )
        yield from render_section(
            'Needs an update first', (package.get_update() for package in self.packages)
        )
        if self.target.has_free_threaded_build:
            yield from render_section(
                f'Blocks free-threaded {self.target.version.text}t',
                (policy.get_free_threading_blocker() for policy in self.policies),
            )

    def render(self) -> str:
        return '\n'.join((*self.render_table(), *self.render_findings()))
