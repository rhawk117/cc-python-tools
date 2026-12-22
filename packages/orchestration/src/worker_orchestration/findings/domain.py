"""Numbered findings from both checkers, the instruction files and reviewers.

Numbers are given once, in scan order, and never reused, so a number the user picked
names the same finding after findings are added or set aside. `subjects` names the
tests, classes or functions a finding is about, for planners that act on them by name.
A `review` finding holds the smell in `rule`, the evidence in `matched` and the suggested
change in `write`.
"""

from typing import TYPE_CHECKING, Literal

import msgspec

from worker_orchestration.errors import OrchestrationError
from worker_orchestration.plans.domain import ConventionChoice
from worker_orchestration.structs import FrozenStruct

if TYPE_CHECKING:
    from collections.abc import Iterable

type FindingSource = Literal[
    'python-idioms', 'test-idioms', 'instructions', 'suite-audit', 'review'
]
type Severity = Literal['error', 'warning']
type Verdict = Literal['open', 'leave']


class UnknownFindingError(OrchestrationError):
    def __init__(self, *, numbers: Iterable[int]) -> None:
        self.numbers = tuple(sorted(numbers))
        listed = ', '.join(map(str, self.numbers))
        super().__init__(f'no finding has the number {listed}')


class FindingDraft(FrozenStruct, frozen=True):
    source: FindingSource
    path: str
    line: int
    rule: str
    severity: Severity
    message: str
    matched: str = ''
    write: str = ''
    docs: str = ''
    subjects: tuple[str, ...] = ()


class Finding(FrozenStruct, frozen=True):
    number: int
    source: FindingSource
    path: str
    line: int
    rule: str
    severity: Severity
    message: str
    matched: str = ''
    write: str = ''
    docs: str = ''
    subjects: tuple[str, ...] = ()
    verdict: Verdict = 'open'
    reason: str = ''

    @property
    def is_open(self) -> bool:
        return self.verdict == 'open'

    @property
    def is_error(self) -> bool:
        return self.severity == 'error'

    def set_aside(self, reason: str) -> Finding:
        return msgspec.structs.replace(self, verdict='leave', reason=reason)


def set_aside_selected(finding: Finding, numbers: frozenset[int], reason: str) -> Finding:
    if finding.number not in numbers:
        return finding

    return finding.set_aside(reason)


def number_finding(draft: FindingDraft, number: int) -> Finding:
    return Finding(number=number, **msgspec.structs.asdict(draft))


class FindingsRecord(FrozenStruct, frozen=True):
    scope: tuple[str, ...]
    test_paths: frozenset[str]
    instruction_files: dict[str, tuple[str, ...]]
    findings: tuple[Finding, ...] = ()
    picked: tuple[int, ...] = ()
    conventions: ConventionChoice | None = None

    @property
    def numbers(self) -> frozenset[int]:
        return frozenset(finding.number for finding in self.findings)

    @property
    def rules(self) -> frozenset[str]:
        return frozenset(finding.rule for finding in self.findings)

    @property
    def picked_findings(self) -> list[Finding]:
        picked_numbers = frozenset(self.picked)
        return [finding for finding in self.findings if finding.number in picked_numbers]

    @property
    def governing_instructions(self) -> list[tuple[str, tuple[str, ...]]]:
        return sorted(self.instruction_files.items())

    def add_draft(self, draft: FindingDraft) -> FindingsRecord:
        finding = number_finding(draft, max(self.numbers, default=0) + 1)
        return msgspec.structs.replace(self, findings=(*self.findings, finding))

    def get_unknown_numbers_problem(self, numbers: Iterable[int]) -> UnknownFindingError | None:
        unknown_numbers = set(numbers).difference(self.numbers)
        if not unknown_numbers:
            return None

        return UnknownFindingError(numbers=unknown_numbers)

    def set_aside(self, numbers: Iterable[int], reason: str) -> FindingsRecord:
        set_aside_numbers = frozenset(numbers)
        findings = tuple(
            set_aside_selected(finding, set_aside_numbers, reason) for finding in self.findings
        )
        return msgspec.structs.replace(self, findings=findings)

    def mark_picked(self, findings: Iterable[Finding]) -> FindingsRecord:
        picked = tuple(sorted(finding.number for finding in findings))
        return msgspec.structs.replace(self, picked=picked)
