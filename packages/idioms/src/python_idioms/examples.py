"""Whether a rule matches its own examples, whatever kind of matcher it uses."""

from dataclasses import dataclass
from itertools import chain, filterfalse
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from python_idioms.errors import MissedExampleError, UnexpectedMatchError

if TYPE_CHECKING:
    from python_idioms.errors import IdiomCheckError
    from python_idioms.rules import RuleExamples


@runtime_checkable
class ExampleMatcher(Protocol):
    def matches_example(self, example: str) -> bool: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class RuleExamplePolicy:
    rule_name: str
    examples: RuleExamples
    example_matcher: ExampleMatcher

    def create_missed_example_error(self, example: str) -> MissedExampleError:
        return MissedExampleError(rule_name=self.rule_name, example=example)

    def create_unexpected_match_error(self, example: str) -> UnexpectedMatchError:
        return UnexpectedMatchError(rule_name=self.rule_name, example=example)

    def get_example_issues(self) -> list[IdiomCheckError]:
        matches_example = self.example_matcher.matches_example
        missed_examples = filterfalse(matches_example, self.examples.match)
        matched_ignores = filter(matches_example, self.examples.ignore)
        return list(
            chain(
                map(self.create_missed_example_error, missed_examples),
                map(self.create_unexpected_match_error, matched_ignores),
            )
        )
