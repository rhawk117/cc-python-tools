"""Numbered findings from both checkers, the instruction files and reviewers.

Numbers are given once, in scan order, and never reused, so a number the user picked
names the same finding after findings are added, set aside or dropped by a rescan.
`subjects` names the tests, classes or functions a finding is about, for planners that act
on them by name. A fixed finding stays in the record as history. A `review` finding holds
the smell in `rule`, the evidence in `matched` and the suggested change in `write`.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING, Literal

import msgspec

from worker_orchestration.core.exception import UnknownFindingError
from worker_orchestration.schemas.base import FrozenStruct
from worker_orchestration.schemas.plans import ConventionChoice

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

type FindingSource = Literal[
    'python-idioms', 'test-idioms', 'instructions', 'suite-audit', 'review'
]
type Severity = Literal['error', 'warning']
type Verdict = Literal['open', 'leave', 'fixed']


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
    subjects: Sequence[str] = ()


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
    subjects: Sequence[str] = ()
    verdict: Verdict = 'open'
    reason: str = ''

    @property
    def is_open(self) -> bool:
        return self.verdict == 'open'

    @property
    def is_fixed(self) -> bool:
        return self.verdict == 'fixed'

    @property
    def is_set_aside(self) -> bool:
        return self.verdict == 'leave'

    @property
    def is_error(self) -> bool:
        return self.severity == 'error'

    def set_aside(self, reason: str) -> Finding:
        return msgspec.structs.replace(self, verdict='leave', reason=reason)

    def mark_fixed(self) -> Finding:
        return msgspec.structs.replace(self, verdict='fixed', reason='')

    def follow_renames(self, renames: Mapping[str, str]) -> Finding:
        return msgspec.structs.replace(self, path=rename_path(self.path, renames))


def rename_path(path: str, renames: Mapping[str, str]) -> str:
    return renames.get(path, path)


def rename_paths(paths: Iterable[str], renames: Mapping[str, str]) -> tuple[str, ...]:
    return tuple(rename_path(path, renames) for path in paths)


def set_aside_selected(finding: Finding, numbers: frozenset[int], reason: str) -> Finding:
    if finding.number not in numbers:
        return finding

    return finding.set_aside(reason)


def mark_fixed_selected(finding: Finding, numbers: frozenset[int]) -> Finding:
    if finding.number not in numbers:
        return finding

    return finding.mark_fixed()


def number_finding(draft: FindingDraft, number: int) -> Finding:
    return Finding(number=number, **msgspec.structs.asdict(draft))


class FindingsRecord(FrozenStruct, frozen=True):
    scope: Sequence[str]
    test_paths: frozenset[str]
    instruction_files: dict[str, Sequence[str]]
    findings: Sequence[Finding] = ()
    picked: Sequence[int] = ()
    conventions: ConventionChoice | None = None
    last_number: int = 0
    commit: str | None = None
    uncommitted_renames: dict[str, str] = msgspec.field(default_factory=dict)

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
    def governing_instructions(self) -> list[tuple[str, Sequence[str]]]:
        return sorted(self.instruction_files.items())

    def add_draft(self, draft: FindingDraft) -> FindingsRecord:
        number = max(self.last_number, *self.numbers, 0) + 1
        findings = (*self.findings, number_finding(draft, number))
        return msgspec.structs.replace(self, findings=findings, last_number=number)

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

    def mark_fixed(self, numbers: Iterable[int]) -> FindingsRecord:
        fixed_numbers = frozenset(numbers)
        findings = tuple(mark_fixed_selected(finding, fixed_numbers) for finding in self.findings)
        return msgspec.structs.replace(self, findings=findings)

    def follow_renames(
        self,
        renames: Mapping[str, str],
        commit: str | None,
        uncommitted_renames: Mapping[str, str],
    ) -> FindingsRecord:
        instruction_files = {
            rename_path(path, renames): rename_paths(governed, renames)
            for path, governed in self.instruction_files.items()
        }
        return msgspec.structs.replace(
            self,
            scope=rename_paths(self.scope, renames),
            test_paths=frozenset(rename_paths(self.test_paths, renames)),
            instruction_files=instruction_files,
            findings=tuple(finding.follow_renames(renames) for finding in self.findings),
            commit=commit,
            uncommitted_renames=dict(uncommitted_renames),
        )

    def mark_picked(self, findings: Iterable[Finding]) -> FindingsRecord:
        picked = tuple(sorted(finding.number for finding in findings))
        return msgspec.structs.replace(self, picked=picked)


class MergedScan(FrozenStruct, frozen=True):
    record: FindingsRecord
    kept: Sequence[int]
    added: Sequence[int]
    dropped: Sequence[int]
