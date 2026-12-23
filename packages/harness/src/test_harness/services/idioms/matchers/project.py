"""Matchers whose expectations come from .property-tests.yaml.

They cover tier folders, assertion rewriting for testkit packages, and the Hypothesis
profiles the root conftest.py registers. Each finds nothing while its expectation is
empty.
"""

from typing import TYPE_CHECKING, Self

import msgspec

from test_harness.schemas.base import FrozenStruct
from test_harness.services.idioms.matchers.base import Match
from test_harness.services.idioms.matchers.calls import iter_call_sites

if TYPE_CHECKING:
    from collections.abc import Iterator

    from test_harness.schemas.config import ProjectConfig
    from test_harness.services.idioms.source import ParsedModule


def registered_names(module: ParsedModule, callee: str) -> frozenset[str]:
    sites = iter_call_sites(module.tree, module.imports)
    calls = (site for site in sites if module.imports.qualify(site.call.func) == callee)
    return frozenset(text for site in calls if (text := site.first_text) is not None)


class TierMatch(FrozenStruct, frozen=True, tag_field='matcher', tag='tier-directory'):
    tiers: frozenset[str] = frozenset()
    exempt: frozenset[str] = frozenset()

    def with_project(self, project: ProjectConfig) -> Self:
        return msgspec.structs.replace(
            self,
            tiers=self.tiers | set(project.tiers),
            exempt=self.exempt | set(project.tier_exempt),
        )

    def describe(self) -> str:
        return 'test module outside the tier folders named in .property-tests.yaml'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        outside = self.tiers.isdisjoint(module.relative.parts)
        exempt = any(map(module.relative.full_match, self.exempt))
        misplaced = outside and not exempt
        if self.tiers and module.is_test_module and misplaced:
            yield Match.on_module(', '.join(sorted(self.tiers)))


class AssertRewriteMatch(FrozenStruct, frozen=True, tag_field='matcher', tag='assert-rewrite'):
    packages: frozenset[str] = frozenset()

    def with_project(self, project: ProjectConfig) -> Self:
        return msgspec.structs.replace(self, packages=self.packages | set(project.testkit_packages))

    def describe(self) -> str:
        return 'root conftest.py without register_assert_rewrite for a testkit package'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        if not module.is_root_conftest:
            return
        registered = registered_names(module, 'pytest.register_assert_rewrite')
        yield from map(Match.on_module, sorted(self.packages - registered))


class RequiredProfilesMatch(
    FrozenStruct, frozen=True, tag_field='matcher', tag='required-profiles'
):
    profiles: frozenset[str] = frozenset()

    def with_project(self, project: ProjectConfig) -> Self:
        return msgspec.structs.replace(
            self, profiles=self.profiles | set(project.required_profiles)
        )

    def describe(self) -> str:
        return 'root conftest.py missing a required Hypothesis profile'

    def find_matches(self, module: ParsedModule) -> Iterator[Match]:
        if not module.is_root_conftest:
            return
        registered = registered_names(module, 'hypothesis.settings.register_profile')
        yield from map(Match.on_module, sorted(self.profiles - registered))
