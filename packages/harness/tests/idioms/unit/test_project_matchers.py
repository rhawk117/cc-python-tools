from typing import TYPE_CHECKING

from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.schemas.config import ProjectConfig
from test_harness.testing.sources import find_rule, find_rule_matches

if TYPE_CHECKING:
    from test_harness.services.idioms.catalog import RuleCatalog
    from test_harness.services.idioms.matchers.base import Match


class TestTierMatch:
    tier_names = st.frozensets(st.sampled_from(('unit', 'integration', 'smoke')), min_size=1)
    folders = st.sampled_from(('unit', 'integration', 'smoke', 'loose', 'helpers'))
    roots = st.sampled_from(('', 'packages/app/'))

    def find_tier_matches(
        self,
        rule_catalog: RuleCatalog,
        relative: str,
        *,
        tiers: tuple[str, ...] = (),
        exempt_roots: tuple[str, ...] = (),
    ) -> list[Match]:
        patterns = tuple(f'{prefix}tests/**/*.py' for prefix in exempt_roots)
        project = ProjectConfig(tiers=tiers, tier_exempt=patterns)
        rule = find_rule(rule_catalog, 'tier-directory', project)
        return find_rule_matches(rule, 'x = 1\n', relative)

    @given(tiers=tier_names, folder=folders)
    @example(tiers=frozenset({'unit'}), folder='loose').via('outside every tier')
    def test_test_module_must_sit_in_a_tier(
        self, rule_catalog: RuleCatalog, *, tiers: frozenset[str], folder: str
    ) -> None:
        relative = f'tests/{folder}/test_sample.py'
        matches = self.find_tier_matches(rule_catalog, relative, tiers=tuple(sorted(tiers)))
        assert len(matches) == int(folder not in tiers)

    @given(exempted=st.frozensets(roots), root=roots)
    @example(exempted=frozenset({''}), root='').via('path matches a tier_exempt pattern')
    @example(exempted=frozenset({''}), root='packages/app/').via('pattern is anchored at the root')
    def test_only_exempt_paths_may_sit_outside_the_tiers(
        self, rule_catalog: RuleCatalog, *, exempted: frozenset[str], root: str
    ) -> None:
        matches = self.find_tier_matches(
            rule_catalog,
            f'{root}tests/loose/test_sample.py',
            tiers=('unit',),
            exempt_roots=tuple(sorted(exempted)),
        )
        assert len(matches) == int(root not in exempted)

    def test_no_tiers_configured_means_no_check(self, rule_catalog: RuleCatalog) -> None:
        assert not self.find_tier_matches(rule_catalog, 'tests/loose/test_sample.py')


class TestRootConftestMatchers:
    profiles = st.frozensets(st.sampled_from(('dev', 'ci', 'thorough')))

    def find_named_profiles(
        self, rule_catalog: RuleCatalog, *, required: frozenset[str], registered: frozenset[str]
    ) -> set[str]:
        project = ProjectConfig(required_profiles=tuple(sorted(required)))
        lines = [f'settings.register_profile({name!r})' for name in sorted(registered)]
        source = '\n'.join(['from hypothesis import settings', *lines]) + '\n'
        rule = find_rule(rule_catalog, 'required-profiles', project)
        return {match.detail for match in find_rule_matches(rule, source, 'conftest.py')}

    def find_rewrite_matches(self, rule_catalog: RuleCatalog, *, registered: bool) -> list[Match]:
        project = ProjectConfig(testkit_packages=('app_testkit',))
        registration = "pytest.register_assert_rewrite('app_testkit')\n" if registered else ''
        rule = find_rule(rule_catalog, 'assert-rewrite', project)
        return find_rule_matches(rule, f'import pytest\n{registration}', 'conftest.py')

    @given(required=profiles, registered=profiles)
    def test_missing_profiles_are_named(
        self, rule_catalog: RuleCatalog, *, required: frozenset[str], registered: frozenset[str]
    ) -> None:
        named = self.find_named_profiles(rule_catalog, required=required, registered=registered)
        assert named == required - registered

    @given(registered=st.booleans())
    def test_testkit_must_be_registered_for_rewriting(
        self, rule_catalog: RuleCatalog, *, registered: bool
    ) -> None:
        matches = self.find_rewrite_matches(rule_catalog, registered=registered)
        assert len(matches) == int(not registered)
