from dataclasses import dataclass

from hypothesis import given
from hypothesis import strategies as st
from python_idioms.core.exception import MissedExampleError, UnexpectedMatchError
from python_idioms.schemas.rules import RuleExamples
from python_idioms.services.examples import RuleExamplePolicy


@dataclass(slots=True, kw_only=True, frozen=True)
class ListedMatcher:
    matching: frozenset[str]

    def matches_example(self, example: str) -> bool:
        return example in self.matching


class TestRuleExamplePolicy:
    snippets = st.sampled_from(('a()', 'b()', 'c()', 'd()'))
    snippet_sets = st.frozensets(snippets)

    @given(match=snippet_sets, ignore=snippet_sets, matching=snippet_sets)
    def test_every_disagreeing_example_is_named(
        self, *, match: frozenset[str], ignore: frozenset[str], matching: frozenset[str]
    ) -> None:
        policy = RuleExamplePolicy(
            rule_name='sample',
            examples=RuleExamples(match=tuple(match), ignore=tuple(ignore)),
            example_matcher=ListedMatcher(matching=matching),
        )
        issues = policy.get_example_issues()
        missed = {issue.example for issue in issues if isinstance(issue, MissedExampleError)}
        unexpected = {issue.example for issue in issues if isinstance(issue, UnexpectedMatchError)}
        assert missed == match - matching
        assert unexpected == ignore & matching
