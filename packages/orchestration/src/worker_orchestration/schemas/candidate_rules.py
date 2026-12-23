"""Suite-audit candidate kinds: what each one names, where it points, and its order.

Every writer of candidates (the scan, `suite-audit measure`, `suite-audit add`) and every
reader (the planner) goes through this table, and a candidate is checked against it
before it is recorded or planned. Subjects name tests for the rules that point at a test
file, and functions or classes for the rules that point at source:

- dead-weight and parametrize-table name one test; example-cluster names its tests.
- weak-test, brittle-test and slow-test name the tests a reader found wanting.
- round-trip names the forward function, then its inverse.
- state-machine names the class, then its mutating methods.
- property names the functions or classes the property is about.
"""

from dataclasses import dataclass
from enum import StrEnum


class CandidateRule(StrEnum):
    DEAD_WEIGHT = 'dead-weight'
    WEAK_TEST = 'weak-test'
    BRITTLE_TEST = 'brittle-test'
    SLOW_TEST = 'slow-test'
    PARAMETRIZE_TABLE = 'parametrize-table'
    EXAMPLE_CLUSTER = 'example-cluster'
    ROUND_TRIP = 'round-trip'
    PROPERTY = 'property'
    STATE_MACHINE = 'state-machine'

    @property
    def shape(self) -> RuleShape:
        return next(shape for shape in RULE_SHAPES if shape.rule is self)

    @property
    def is_repair(self) -> bool:
        return self in {
            CandidateRule.WEAK_TEST,
            CandidateRule.BRITTLE_TEST,
            CandidateRule.SLOW_TEST,
        }

    @property
    def is_replacement(self) -> bool:
        return self in {CandidateRule.PARAMETRIZE_TABLE, CandidateRule.EXAMPLE_CLUSTER}

    @property
    def is_rewrite(self) -> bool:
        return self.is_repair or self.is_replacement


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
    RuleShape(rule=CandidateRule.WEAK_TEST, min_subjects=1, max_subjects=None, on_tests=True),
    RuleShape(rule=CandidateRule.BRITTLE_TEST, min_subjects=1, max_subjects=None, on_tests=True),
    RuleShape(rule=CandidateRule.SLOW_TEST, min_subjects=1, max_subjects=None, on_tests=True),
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
