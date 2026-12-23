"""The test rule catalog: assets/rules.yaml decoded into rules, each a description plus a
matcher, and the selection a project's overrides and expectations produce.
"""

from dataclasses import dataclass
from importlib.resources import files
from itertools import chain
from typing import TYPE_CHECKING, Literal, Self

import msgspec
from python_idioms.schemas.rules import Catalog, Rule, load_catalog
from python_idioms.services.markdown import TABLE_CELL_RENDERER

from test_harness.services.idioms.matchers.asserts import AssertMatch
from test_harness.services.idioms.matchers.calls import CallMatch
from test_harness.services.idioms.matchers.fixtures import (
    AssignedNameMatch,
    GivenFixtureMatch,
    GivenUsefixturesMatch,
    ParameterMatch,
    ScopedFixtureMethodMatch,
)
from test_harness.services.idioms.matchers.project import (
    AssertRewriteMatch,
    RequiredProfilesMatch,
    TierMatch,
)

if TYPE_CHECKING:
    from test_harness.schemas.config import ProjectConfig

type SuiteCategory = Literal['strategies', 'fixtures', 'assertions', 'settings', 'layout']
type MatchSpec = (
    CallMatch
    | AssertMatch
    | GivenFixtureMatch
    | GivenUsefixturesMatch
    | ScopedFixtureMethodMatch
    | ParameterMatch
    | AssignedNameMatch
    | TierMatch
    | AssertRewriteMatch
    | RequiredProfilesMatch
)
type SuiteRule = Rule[SuiteCategory, MatchSpec]


def configure_match(match: MatchSpec, project: ProjectConfig) -> MatchSpec:
    if isinstance(match, TierMatch | AssertRewriteMatch | RequiredProfilesMatch):
        return match.with_project(project)
    return match


def configure_rule(rule: SuiteRule, project: ProjectConfig) -> SuiteRule:
    severity = project.rules.severity.get(rule.name, rule.severity)
    match = configure_match(rule.match, project)
    return msgspec.structs.replace(rule, severity=severity, match=match)


def describe_rule_row(rule: SuiteRule) -> str:
    docs = f'[link]({rule.docs})' if rule.docs else 'convention'
    return TABLE_CELL_RENDERER.render(
        t'| {rule.name:code} | {rule.category} | {rule.severity} | {rule.match.describe()} '
        t'| {rule.intent} | {rule.write} | {docs:raw} |'
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class RuleCatalog:
    rules: tuple[SuiteRule, ...]

    @classmethod
    def bundled(cls) -> Self:
        rules_file = files('test_harness').joinpath('assets', 'rules.yaml')
        return cls(rules=load_catalog(rules_file, Catalog[SuiteRule]).rules)

    def select(self, project: ProjectConfig) -> tuple[SuiteRule, ...]:
        enabled = (rule for rule in self.rules if rule.name not in project.rules.disable)
        return tuple(configure_rule(rule, project) for rule in enabled)

    def render_markdown(self) -> str:
        header = [
            '| Rule | Category | Severity | Matches | Intent | Write | Docs |',
            '|---|---|---|---|---|---|---|',
        ]
        return '\n'.join(list(chain(header, map(describe_rule_row, self.rules))))
