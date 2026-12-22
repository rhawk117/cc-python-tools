"""The rule catalog: rules.yaml decoded into rules, each a description plus a matcher,
and the selection a project's overrides and expectations produce.
"""

from importlib.resources import files
from typing import TYPE_CHECKING, Self

import msgspec

from test_harness.config import Severity
from test_harness.idioms.matchers.asserts import AssertMatch
from test_harness.idioms.matchers.calls import CallMatch
from test_harness.idioms.matchers.fixtures import (
    AssignedNameMatch,
    GivenFixtureMatch,
    GivenUsefixturesMatch,
    ParameterMatch,
    ScopedFixtureMethodMatch,
)
from test_harness.idioms.matchers.project import (
    AssertRewriteMatch,
    RequiredProfilesMatch,
    TierMatch,
)
from test_harness.structs import FrozenStruct

if TYPE_CHECKING:
    from collections.abc import Iterator

    from test_harness.config import ProjectConfig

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


def configure_match(match: MatchSpec, project: ProjectConfig) -> MatchSpec:
    if isinstance(match, TierMatch | AssertRewriteMatch | RequiredProfilesMatch):
        return match.with_project(project)
    return match


class Rule(FrozenStruct, frozen=True):
    rule_id: str = msgspec.field(name='id')
    severity: Severity
    message: str
    idiom: str
    source: str
    match: MatchSpec

    def configured_for(self, project: ProjectConfig) -> Self:
        severity = project.rules.severity.get(self.rule_id, self.severity)
        match = configure_match(self.match, project)
        return msgspec.structs.replace(self, severity=severity, match=match)

    @property
    def source_cell(self) -> str:
        return f'[link]({self.source})' if self.source.startswith('http') else self.source


def escape_cell(text: str) -> str:
    return ' '.join(text.replace('|', r'\|').split())


class RuleCatalog(FrozenStruct, frozen=True):
    rules: tuple[Rule, ...]

    @classmethod
    def bundled(cls) -> Self:
        document = files('test_harness.idioms').joinpath('rules.yaml').read_bytes()
        return msgspec.yaml.decode(document, type=cls)

    def select(self, project: ProjectConfig) -> tuple[Rule, ...]:
        enabled = (rule for rule in self.rules if rule.rule_id not in project.rules.disable)
        return tuple(rule.configured_for(project) for rule in enabled)

    def render_markdown(self) -> str:
        header = [
            '| Rule | Severity | Matches | Problem | Idiom | Source |',
            '|---|---|---|---|---|---|',
        ]
        return '\n'.join([*header, *self.iter_rows()])

    def iter_rows(self) -> Iterator[str]:
        for rule in self.rules:
            cells = (
                f'`{rule.rule_id}`',
                rule.severity,
                escape_cell(rule.match.describe()),
                escape_cell(rule.message),
                escape_cell(rule.idiom),
                rule.source_cell,
            )
            row = ' | '.join(cells)
            yield f'| {row} |'
