from collections import Counter
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from python_idioms.services.examples import RuleExamplePolicy
from test_harness.schemas.config import ProjectConfig, RuleOverrides
from test_harness.services.idioms.matchers.calls import CallMatch
from test_harness.testing.sources import SampleMatcher

if TYPE_CHECKING:
    from python_idioms.schemas.rules import Severity
    from test_harness.services.idioms.catalog import RuleCatalog


class TestRuleCatalog:
    severities = st.sampled_from(('error', 'warning'))
    project_rules = frozenset({'tier-directory', 'assert-rewrite', 'required-profiles'})

    def test_rule_ids_are_unique(self, rule_catalog: RuleCatalog) -> None:
        counts = Counter(rule.name for rule in rule_catalog.rules)
        repeated = {rule_id for rule_id, count in counts.items() if count > 1}
        assert not repeated

    def test_rules_agree_with_their_examples(self, rule_catalog: RuleCatalog) -> None:
        policies = (
            RuleExamplePolicy(
                rule_name=rule.name,
                examples=rule.examples,
                example_matcher=SampleMatcher(rule=rule),
            )
            for rule in rule_catalog.rules
        )
        issues = {str(issue) for policy in policies for issue in policy.get_example_issues()}
        assert not issues

    def test_only_project_rules_lack_examples(self, rule_catalog: RuleCatalog) -> None:
        lacking = {
            rule.name
            for rule in rule_catalog.rules
            if not (rule.examples.match and rule.examples.ignore)
        }
        assert lacking == self.project_rules

    def test_every_rule_describes_its_matcher(self, rule_catalog: RuleCatalog) -> None:
        undescribed = {rule.name for rule in rule_catalog.rules if not rule.match.describe()}
        assert not undescribed

    def test_call_rule_descriptions_name_their_callees(self, rule_catalog: RuleCatalog) -> None:
        unnamed = {
            rule.name
            for rule in rule_catalog.rules
            if isinstance(rule.match, CallMatch)
            and not all(name in rule.match.describe() for name in rule.match.callees)
        }
        assert not unnamed

    def test_markdown_table_lists_every_rule(self, rule_catalog: RuleCatalog) -> None:
        table = rule_catalog.render_markdown()
        missing = {rule.name for rule in rule_catalog.rules if f'`{rule.name}`' not in table}
        assert not missing

    @given(data=st.data())
    def test_disabled_rules_are_left_out(
        self, rule_catalog: RuleCatalog, *, data: st.DataObject
    ) -> None:
        every_id = sorted(rule.name for rule in rule_catalog.rules)
        disabled = data.draw(st.frozensets(st.sampled_from(every_id)), label='disabled')
        project = ProjectConfig(rules=RuleOverrides(disable=disabled))
        selected = {rule.name for rule in rule_catalog.select(project)}
        assert selected == set(every_id) - disabled

    @given(data=st.data(), severity=severities)
    def test_severity_override_applies_to_its_rule_only(
        self, rule_catalog: RuleCatalog, *, data: st.DataObject, severity: Severity
    ) -> None:
        every_id = sorted(rule.name for rule in rule_catalog.rules)
        chosen = data.draw(st.sampled_from(every_id), label='chosen')
        project = ProjectConfig(rules=RuleOverrides(severity={chosen: severity}))
        bundled = {rule.name: rule.severity for rule in rule_catalog.rules}
        selected = {rule.name: rule.severity for rule in rule_catalog.select(project)}
        assert selected == bundled | {chosen: severity}
