"""Suite-audit candidate kinds: what each one names, where it points, and its order.

Every writer of candidates (the scan, the worth import, `suite-audit add`) and every
reader (the planner) goes through this table, and a candidate is checked against it
before it is recorded or planned. Subjects name tests for the rules that point at a test
file, and functions or classes for the rules that point at source:

- dead-weight and parametrize-table name one test; example-cluster names its tests.
- round-trip names the forward function, then its inverse.
- state-machine names the class, then its mutating methods.
- property names the functions or classes the property is about.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Self

from worker_orchestration.errors import OrchestrationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.findings.domain import Finding, FindingDraft


class CandidateRule(StrEnum):
    DEAD_WEIGHT = 'dead-weight'
    PARAMETRIZE_TABLE = 'parametrize-table'
    EXAMPLE_CLUSTER = 'example-cluster'
    ROUND_TRIP = 'round-trip'
    PROPERTY = 'property'
    STATE_MACHINE = 'state-machine'

    @property
    def shape(self) -> RuleShape:
        return next(shape for shape in RULE_SHAPES if shape.rule is self)

    @property
    def is_rewrite(self) -> bool:
        return self in {CandidateRule.PARAMETRIZE_TABLE, CandidateRule.EXAMPLE_CLUSTER}


@dataclass(slots=True, kw_only=True, frozen=True)
class RuleShape:
    rule: CandidateRule
    min_subjects: int
    max_subjects: int | None
    on_tests: bool
    addable: bool = True

    @property
    def plan_order(self) -> int:
        return list(CandidateRule).index(self.rule)

    @property
    def target(self) -> str:
        if self.on_tests:
            return 'a test file'

        return 'a source file'

    def accepts_count(self, count: int) -> bool:
        within_maximum = self.max_subjects is None or count <= self.max_subjects
        return count >= self.min_subjects and within_maximum


RULE_SHAPES = (
    RuleShape(
        rule=CandidateRule.DEAD_WEIGHT,
        min_subjects=1,
        max_subjects=1,
        on_tests=True,
        addable=False,
    ),
    RuleShape(
        rule=CandidateRule.PARAMETRIZE_TABLE,
        min_subjects=1,
        max_subjects=1,
        on_tests=True,
    ),
    RuleShape(
        rule=CandidateRule.EXAMPLE_CLUSTER,
        min_subjects=1,
        max_subjects=None,
        on_tests=True,
    ),
    RuleShape(rule=CandidateRule.ROUND_TRIP, min_subjects=2, max_subjects=2, on_tests=False),
    RuleShape(rule=CandidateRule.PROPERTY, min_subjects=1, max_subjects=None, on_tests=False),
    RuleShape(
        rule=CandidateRule.STATE_MACHINE,
        min_subjects=2,
        max_subjects=None,
        on_tests=False,
    ),
)
ADDABLE_RULES = tuple(shape.rule.value for shape in RULE_SHAPES if shape.addable)


class UnknownRuleError(OrchestrationError):
    def __init__(self, *, rule: str) -> None:
        self.rule = rule
        super().__init__(f'{rule} is not a suite-audit rule')


class SubjectCountError(OrchestrationError):
    def __init__(self, *, location: str, rule: str, count: int) -> None:
        self.location = location
        self.rule = rule
        self.count = count
        super().__init__(f'{location}: {rule} cannot name {count} subject(s)')


class MisplacedCandidateError(OrchestrationError):
    def __init__(self, *, location: str, rule: str, target: str) -> None:
        self.location = location
        self.rule = rule
        self.target = target
        super().__init__(f'{location}: {rule} must point at {target}')


type CandidateProblem = UnknownRuleError | SubjectCountError | MisplacedCandidateError


@dataclass(slots=True, kw_only=True, frozen=True)
class CandidatePolicy:
    rule: str
    path: str
    subjects: Sequence[str]
    test_paths: frozenset[str]

    @classmethod
    def of(cls, candidate: Finding | FindingDraft, test_paths: frozenset[str]) -> Self:
        return cls(
            rule=candidate.rule,
            path=candidate.path,
            subjects=candidate.subjects,
            test_paths=test_paths,
        )

    @property
    def points_at_tests(self) -> bool:
        return self.path in self.test_paths

    def get_candidate_problem(self) -> CandidateProblem | None:
        if self.rule not in set(CandidateRule):
            return UnknownRuleError(rule=self.rule)

        shape = CandidateRule(self.rule).shape
        if not shape.accepts_count(len(self.subjects)):
            return SubjectCountError(location=self.path, rule=self.rule, count=len(self.subjects))

        if shape.on_tests != self.points_at_tests:
            return MisplacedCandidateError(location=self.path, rule=self.rule, target=shape.target)

        return None
