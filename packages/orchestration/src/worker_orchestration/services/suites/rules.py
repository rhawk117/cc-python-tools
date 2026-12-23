"""The check every suite-audit candidate passes before it is recorded or planned."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from worker_orchestration.core.exception import (
    MisplacedCandidateError,
    SubjectCountError,
    UnknownRuleError,
)
from worker_orchestration.schemas.candidate_rules import CandidateRule

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.schemas.findings import Finding, FindingDraft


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
