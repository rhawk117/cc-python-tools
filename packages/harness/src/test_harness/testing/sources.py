"""Test support for the idiom matchers: identifier strategies and parsed sample modules."""

import ast
import textwrap
from dataclasses import dataclass
from pathlib import PurePath
from typing import TYPE_CHECKING

from hypothesis import strategies as st

from test_harness.core.exception import HarnessError
from test_harness.schemas.config import ProjectConfig
from test_harness.services.idioms.source import ParsedModule

if TYPE_CHECKING:
    from test_harness.services.idioms.catalog import RuleCatalog, SuiteRule
    from test_harness.services.idioms.matchers.base import Match

identifiers = st.from_regex(r'x[a-z0-9_]{0,10}', fullmatch=True)


class SampleSyntaxError(HarnessError):
    def __init__(self, *, source: str) -> None:
        self.source = source
        super().__init__(f'sample source does not parse:\n{source}')


class SampleShapeError(HarnessError):
    def __init__(self, *, relative: PurePath) -> None:
        self.relative = relative
        super().__init__(f'{relative} does not end with an expression statement')


def parse_sample(source: str, relative: str = 'tests/unit/test_sample.py') -> ParsedModule:
    text = textwrap.dedent(source)
    if (module := ParsedModule.parse(text, PurePath(relative))) is None:
        raise SampleSyntaxError(source=text)
    return module


def last_expression(module: ParsedModule) -> ast.expr:
    statement = module.tree.body[-1]
    if not isinstance(statement, ast.Expr):
        raise SampleShapeError(relative=module.relative)
    return statement.value


def find_rule(catalog: RuleCatalog, rule_id: str, project: ProjectConfig) -> SuiteRule:
    return next(rule for rule in catalog.select(project) if rule.name == rule_id)


def find_rule_matches(
    rule: SuiteRule, source: str, relative: str = 'tests/unit/test_sample.py'
) -> list[Match]:
    return list(rule.match.find_matches(parse_sample(source, relative)))


def count_rule_matches(catalog: RuleCatalog, rule_id: str, source: str) -> int:
    rule = find_rule(catalog, rule_id, ProjectConfig())
    return len(find_rule_matches(rule, source))


@dataclass(slots=True, kw_only=True, frozen=True)
class SampleMatcher:
    rule: SuiteRule

    def matches_example(self, example: str) -> bool:
        return bool(find_rule_matches(self.rule, example))
