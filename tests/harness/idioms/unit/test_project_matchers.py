from typing import TYPE_CHECKING

from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.config import ProjectConfig

from tests.harness.support.sources import find_rule, find_rule_matches

if TYPE_CHECKING:
    from test_harness.idioms.catalog import RuleCatalog


class TestTierMatch:
    tier_names = st.frozensets(st.sampled_from(('unit', 'integration', 'smoke')), min_size=1)
    folders = st.sampled_from(('unit', 'integration', 'smoke', 'loose', 'helpers'))

    @given(tiers=tier_names, folder=folders)
    @example(tiers=frozenset({'unit'}), folder='loose').via('outside every tier')
    def test_test_module_must_sit_in_a_tier(
        self, rule_catalog: RuleCatalog, *, tiers: frozenset[str], folder: str
    ) -> None:
        project = ProjectConfig(tiers=tuple(sorted(tiers)))
        rule = find_rule(rule_catalog, 'tier-directory', project)
        matches = find_rule_matches(rule, 'x = 1\n', f'tests/{folder}/test_sample.py')
        assert len(matches) == int(folder not in tiers)

    def test_no_tiers_configured_means_no_check(self, rule_catalog: RuleCatalog) -> None:
        rule = find_rule(rule_catalog, 'tier-directory', ProjectConfig())
        assert not find_rule_matches(rule, 'x = 1\n', 'tests/loose/test_sample.py')


class TestRootConftestMatchers:
    profiles = st.frozensets(st.sampled_from(('dev', 'ci', 'thorough')))

    @given(required=profiles, registered=profiles)
    def test_missing_profiles_are_named(
        self,
        rule_catalog: RuleCatalog,
        required: frozenset[str],
        registered: frozenset[str],
    ) -> None:
        project = ProjectConfig(required_profiles=tuple(sorted(required)))
        lines = [f'settings.register_profile({name!r})' for name in sorted(registered)]
        source = '\n'.join(['from hypothesis import settings', *lines]) + '\n'
        rule = find_rule(rule_catalog, 'required-profiles', project)
        named = {match.detail for match in find_rule_matches(rule, source, 'conftest.py')}
        assert named == required - registered

    @given(registered=st.booleans())
    def test_testkit_must_be_registered_for_rewriting(
        self, rule_catalog: RuleCatalog, *, registered: bool
    ) -> None:
        project = ProjectConfig(testkit_packages=('app_testkit',))
        registration = "pytest.register_assert_rewrite('app_testkit')\n" if registered else ''
        rule = find_rule(rule_catalog, 'assert-rewrite', project)
        matches = find_rule_matches(rule, f'import pytest\n{registration}', 'conftest.py')
        assert len(matches) == int(not registered)
