"""Carries numbers, verdicts and reasons from a recorded scan to a rescan of the same files.

Checker findings with one identity pair in line order when their group kept its size. In a
group that grew or shrank, findings on the same line pair first, and the rest pair in line
order only when the group shrank while the unpaired old findings share one verdict and
reason; any other rescanned finding is new. A fixed finding never pairs. Every finding on a
missing file is dropped. Otherwise instruction, review and fixed findings stay, as do
checker findings outside the rescanned scope.
"""

from dataclasses import dataclass
from functools import reduce
from itertools import chain, groupby
from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec

from worker_orchestration.core.exception import ConventionsChangedError
from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord, MergedScan
from worker_orchestration.services.findings.verification import (
    group_by_identity,
    is_checker_finding,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.schemas.findings import Finding
    from worker_orchestration.schemas.plans import ConventionChoice
    from worker_orchestration.services.findings.verification import FindingIdentity

type FindingPair = tuple[Finding, Finding]


def map_by_line(findings: Iterable[Finding]) -> dict[int, list[Finding]]:
    by_line = attrgetter('line')
    line_groups = groupby(sorted(findings, key=by_line), key=by_line)
    return {line: list(group) for line, group in line_groups}


def map_by_identity(findings: Iterable[Finding]) -> dict[FindingIdentity, list[Finding]]:
    return {identity: list(group) for identity, group in group_by_identity(findings)}


def carry_judgment(pair: FindingPair) -> Finding:
    previous, rescanned = pair
    return msgspec.structs.replace(
        rescanned, number=previous.number, verdict=previous.verdict, reason=previous.reason
    )


def pair_in_line_order(
    previous: Iterable[Finding], rescanned: Iterable[Finding]
) -> list[FindingPair]:
    by_line = attrgetter('line')
    return list(zip(sorted(previous, key=by_line), sorted(rescanned, key=by_line), strict=False))


def get_conventions_problem(
    *, recorded: ConventionChoice | None, requested: ConventionChoice | None
) -> ConventionsChangedError | None:
    if recorded is None or requested is None or recorded == requested:
        return None

    return ConventionsChangedError(recorded=recorded, requested=requested)


@dataclass(slots=True, kw_only=True, frozen=True)
class IdentityPairing:
    previous: Sequence[Finding]
    rescanned: Sequence[Finding]

    @property
    def same_line_pairs(self) -> list[FindingPair]:
        rescanned_lines = map_by_line(self.rescanned)
        line_pairs = (
            zip(group, rescanned_lines.get(line, ()), strict=False)
            for line, group in map_by_line(self.previous).items()
        )
        return list(chain.from_iterable(line_pairs))

    def allows_line_order(self, unpaired_previous: Iterable[Finding]) -> bool:
        judgments = {(finding.verdict, finding.reason) for finding in unpaired_previous}
        return len(self.rescanned) < len(self.previous) and len(judgments) <= 1

    def pair_findings(self) -> list[FindingPair]:
        if len(self.rescanned) == len(self.previous):
            return pair_in_line_order(self.previous, self.rescanned)

        same_line_pairs = self.same_line_pairs
        paired_previous = {previous.number for previous, _ in same_line_pairs}
        paired_rescanned = {rescanned.number for _, rescanned in same_line_pairs}
        unpaired_previous = [item for item in self.previous if item.number not in paired_previous]
        if not self.allows_line_order(unpaired_previous):
            return same_line_pairs

        unpaired_rescanned = (
            item for item in self.rescanned if item.number not in paired_rescanned
        )
        ordered_pairs = pair_in_line_order(unpaired_previous, unpaired_rescanned)
        return list(chain(same_line_pairs, ordered_pairs))


@dataclass(slots=True, kw_only=True, frozen=True)
class RescanMerge:
    previous: FindingsRecord
    rescanned: FindingsRecord
    missing_paths: frozenset[str]

    def is_rescanned(self, finding: Finding) -> bool:
        if finding.is_fixed or not is_checker_finding(finding):
            return False

        return finding.path in self.rescanned.scope

    def is_retained(self, finding: Finding) -> bool:
        return not (finding.path in self.missing_paths or self.is_rescanned(finding))

    def pair_findings(self) -> list[FindingPair]:
        previous_groups = map_by_identity(filter(self.is_rescanned, self.previous.findings))
        pairings = (
            IdentityPairing(previous=previous_groups.get(identity, []), rescanned=group)
            for identity, group in map_by_identity(self.rescanned.findings).items()
        )
        return list(chain.from_iterable(map(IdentityPairing.pair_findings, pairings)))

    def number_unpaired(self, pairs: Iterable[FindingPair]) -> Sequence[Finding]:
        paired_numbers = {rescanned.number for _, rescanned in pairs}
        drafts = (
            msgspec.convert(finding, FindingDraft, from_attributes=True)
            for finding in self.rescanned.findings
            if finding.number not in paired_numbers
        )
        numbered = reduce(FindingsRecord.add_draft, drafts, self.previous)
        previous_numbers = self.previous.numbers
        return [finding for finding in numbered.findings if finding.number not in previous_numbers]

    def merge_paths(self, previous: Iterable[str], rescanned: Iterable[str]) -> list[str]:
        return sorted(set(chain(previous, rescanned)) - self.missing_paths)

    def merge_instruction_files(self) -> dict[str, Sequence[str]]:
        previous = self.previous.instruction_files
        rescanned = self.rescanned.instruction_files
        governed_paths = {
            path: self.merge_paths(previous.get(path, ()), rescanned.get(path, ()))
            for path in self.merge_paths(previous, rescanned)
        }
        return {path: tuple(governed) for path, governed in governed_paths.items() if governed}

    def merge_records(self) -> MergedScan:
        pairs = self.pair_findings()
        added_findings = self.number_unpaired(pairs)
        retained = filter(self.is_retained, self.previous.findings)
        kept_findings = list(chain(retained, map(carry_judgment, pairs)))
        kept = frozenset(finding.number for finding in kept_findings)
        added = tuple(finding.number for finding in added_findings)
        record = FindingsRecord(
            scope=tuple(self.merge_paths(self.previous.scope, self.rescanned.scope)),
            test_paths=frozenset(
                self.merge_paths(self.previous.test_paths, self.rescanned.test_paths)
            ),
            instruction_files=self.merge_instruction_files(),
            findings=tuple(sorted(chain(kept_findings, added_findings), key=attrgetter('number'))),
            picked=tuple(number for number in self.previous.picked if number in kept),
            conventions=self.rescanned.conventions or self.previous.conventions,
            last_number=max(self.previous.last_number, *self.previous.numbers, *added, 0),
            commit=self.rescanned.commit,
            uncommitted_renames=self.rescanned.uncommitted_renames,
        )
        return MergedScan(
            record=record,
            kept=tuple(sorted(kept)),
            added=added,
            dropped=tuple(sorted(self.previous.numbers - kept)),
        )
