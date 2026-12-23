"""Whether a pattern rule matches its own examples and binds every variable its write uses."""

from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from python_idioms.core.exception import UnboundWriteVariableError
from python_idioms.services.examples import RuleExamplePolicy
from python_idioms.services.matching import IdiomIndex
from python_idioms.services.patterns import find_metavariables, parse_example

if TYPE_CHECKING:
    from python_idioms.core.exception import (
        IdiomCheckError,
    )
    from python_idioms.schemas.domain import IdiomRule


@dataclass(slots=True, kw_only=True, frozen=True)
class IdiomRulePolicy:
    rule: IdiomRule
    rule_index: IdiomIndex

    @property
    def example_policy(self) -> RuleExamplePolicy:
        return RuleExamplePolicy(
            rule_name=self.rule.name, examples=self.rule.examples, example_matcher=self
        )

    def matches_example(self, example: str) -> bool:
        example_module = parse_example(self.rule.name, example)
        return bool(self.rule_index.find_findings(example_module))

    def find_unbound_variables(self, pattern: str) -> set[str]:
        rendered_text = f'{self.rule.intent} {self.rule.write}'
        return find_metavariables(rendered_text).difference(find_metavariables(pattern))

    def create_unbound_variable_error(self, variable: str) -> UnboundWriteVariableError:
        return UnboundWriteVariableError(rule_name=self.rule.name, variable=variable)

    def get_rule_issues(self) -> list[IdiomCheckError]:
        patterns = self.rule.match.patterns
        unbound_variables = set[str]().union(*map(self.find_unbound_variables, patterns))
        return list(
            chain(
                self.example_policy.get_example_issues(),
                map(self.create_unbound_variable_error, sorted(unbound_variables)),
            )
        )


def create_rule_policy(rule: IdiomRule) -> IdiomRulePolicy:
    return IdiomRulePolicy(rule=rule, rule_index=IdiomIndex().mount([rule]))
