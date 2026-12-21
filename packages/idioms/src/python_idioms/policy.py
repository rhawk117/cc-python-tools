"""Whether a rule matches its own examples and binds every variable its write uses."""

from dataclasses import dataclass
from itertools import chain, filterfalse
from typing import TYPE_CHECKING

from python_idioms.errors import (
    MissedExampleError,
    UnboundWriteVariableError,
    UnexpectedMatchError,
)
from python_idioms.matching import IdiomIndex
from python_idioms.patterns import find_metavariables, parse_example

if TYPE_CHECKING:
    from python_idioms.domain import IdiomRule
    from python_idioms.errors import (
        IdiomCheckError,
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class IdiomRulePolicy:
    rule: IdiomRule
    rule_index: IdiomIndex

    def matches_example(self, example: str) -> bool:
        example_module = parse_example(self.rule.name, example)
        return bool(self.rule_index.find_findings(example_module))

    def find_unbound_variables(self, pattern: str) -> set[str]:
        rendered_text = f'{self.rule.intent} {self.rule.write}'
        return find_metavariables(rendered_text).difference(find_metavariables(pattern))

    def create_missed_example_error(self, example: str) -> MissedExampleError:
        return MissedExampleError(rule_name=self.rule.name, example=example)

    def create_unexpected_match_error(self, example: str) -> UnexpectedMatchError:
        return UnexpectedMatchError(rule_name=self.rule.name, example=example)

    def create_unbound_variable_error(self, variable: str) -> UnboundWriteVariableError:
        return UnboundWriteVariableError(rule_name=self.rule.name, variable=variable)

    def get_rule_issues(self) -> list[IdiomCheckError]:
        examples = self.rule.examples
        missed_examples = filterfalse(self.matches_example, examples.match)
        matched_ignores = filter(self.matches_example, examples.ignore)
        unbound_variables = set[str]().union(*map(self.find_unbound_variables, self.rule.patterns))
        return list(
            chain(
                map(self.create_missed_example_error, missed_examples),
                map(self.create_unexpected_match_error, matched_ignores),
                map(self.create_unbound_variable_error, sorted(unbound_variables)),
            )
        )


def create_rule_policy(rule: IdiomRule) -> IdiomRulePolicy:
    return IdiomRulePolicy(rule=rule, rule_index=IdiomIndex().mount([rule]))
