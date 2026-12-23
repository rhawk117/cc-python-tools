"""Which picked findings a rescan still reports, and what the fixes introduced.

A checker finding is identified by its source, file, rule and matched code, since fixes
move line numbers. Test-idiom findings carry their stripped source line as matched
code, but one file can still hold several findings with the same identity when the same
code appears twice; they are counted, not matched one to one. Each
occurrence that disappeared counts as fixed against the picked findings first, and each
occurrence beyond the scan's count is new. A fixed finding does not count as recorded,
and a picked one is still reported as fixed. Instruction and review findings have no
checker, so those not yet fixed come back for the orchestrator to recheck by reading.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import chain, filterfalse, groupby, islice, starmap
from operator import attrgetter
from typing import TYPE_CHECKING

from worker_orchestration.schemas.base import FrozenStruct
from worker_orchestration.schemas.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Iterable

    from worker_orchestration.schemas.findings import FindingsRecord

type FindingIdentity = tuple[str, str, str, str]


def identify_finding(finding: Finding) -> FindingIdentity:
    return (finding.source, finding.path, finding.rule, finding.matched)


def is_checker_finding(finding: Finding) -> bool:
    return finding.source not in {'instructions', 'review'}


def group_by_identity(
    findings: Iterable[Finding],
) -> Iterable[tuple[FindingIdentity, Iterable[Finding]]]:
    return groupby(sorted(findings, key=identify_finding), key=identify_finding)


class FixVerificationReport(FrozenStruct, frozen=True):
    fixed: Sequence[Finding]
    remaining: Sequence[Finding]
    introduced: Sequence[Finding]
    reread: Sequence[Finding]

    @property
    def is_clean(self) -> bool:
        return not (self.remaining or self.introduced)


@dataclass(slots=True, kw_only=True, frozen=True)
class FixVerification:
    record: FindingsRecord
    rescanned: FindingsRecord

    @property
    def recorded_counts(self) -> Counter[FindingIdentity]:
        unfixed_findings = filterfalse(attrgetter('is_fixed'), self.record.findings)
        return Counter(map(identify_finding, unfixed_findings))

    @property
    def rescanned_counts(self) -> Counter[FindingIdentity]:
        return Counter(map(identify_finding, self.rescanned.findings))

    def select_remaining_in_group(
        self, identity: FindingIdentity, group: Iterable[Finding]
    ) -> list[Finding]:
        picked = list(group)
        removed_count = self.recorded_counts[identity] - self.rescanned_counts[identity]
        remaining_count = max(len(picked) - max(removed_count, 0), 0)
        return list(islice(picked, remaining_count))

    def select_introduced_in_group(
        self, identity: FindingIdentity, group: Iterable[Finding]
    ) -> list[Finding]:
        rescanned = list(group)
        new_count = max(len(rescanned) - self.recorded_counts[identity], 0)
        return list(islice(rescanned, new_count))

    def select_remaining(self, picked: Sequence[Finding]) -> list[Finding]:
        groups = group_by_identity(picked)
        return list(chain.from_iterable(starmap(self.select_remaining_in_group, groups)))

    def select_introduced(self) -> list[Finding]:
        groups = group_by_identity(self.rescanned.findings)
        return list(chain.from_iterable(starmap(self.select_introduced_in_group, groups)))

    def verify_fixes(self) -> FixVerificationReport:
        picked = list(filter(is_checker_finding, self.record.picked_findings))
        remaining = self.select_remaining(list(filterfalse(attrgetter('is_fixed'), picked)))
        remaining_numbers = {finding.number for finding in remaining}
        unfixed_picked = filterfalse(attrgetter('is_fixed'), self.record.picked_findings)
        return FixVerificationReport(
            fixed=tuple(item for item in picked if item.number not in remaining_numbers),
            remaining=tuple(remaining),
            introduced=tuple(self.select_introduced()),
            reread=tuple(filterfalse(is_checker_finding, unfixed_picked)),
        )
