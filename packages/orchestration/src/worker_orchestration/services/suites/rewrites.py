"""Settles which slice owns a test that several picked candidates name.

A property that replaces a table or a cluster also replaces its dead tests. A dead test that
is only weak, brittle or slow is deleted, not repaired. The rewrites that still share a test
become one group, so that no worker looks for a test another one replaced.
"""

from dataclasses import dataclass
from itertools import chain
from types import MappingProxyType
from typing import TYPE_CHECKING

import msgspec

from worker_orchestration.schemas.candidate_rules import CandidateRule

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.schemas.findings import Finding

REWRITE_ASKS = MappingProxyType({
    CandidateRule.WEAK_TEST: (
        'the exact value or state {names} must assert, so that a wrong result fails them'
    ),
    CandidateRule.BRITTLE_TEST: (
        'what {names} must assert through the public interface, so that a change of the '
        'internals leaves them passing'
    ),
    CandidateRule.SLOW_TEST: (
        'how {names} check the same behavior without sleeping, the real clock, unseeded '
        'random values, the network or state shared with another test'
    ),
    CandidateRule.PARAMETRIZE_TABLE: (
        'the property that replaces {names}: what it claims for every input, the strategy '
        'for those inputs, and the cases to pin with @example'
    ),
    CandidateRule.EXAMPLE_CLUSTER: (
        'the property that replaces {names}: what it claims for every input, the strategy '
        'for those inputs, and the cases to pin with @example'
    ),
})


def describe_names(names: Sequence[str]) -> str:
    return ', '.join(names)


@dataclass(slots=True, kw_only=True, frozen=True)
class RewriteGroup:
    candidates: Sequence[Finding]

    @property
    def names(self) -> list[str]:
        return list(dict.fromkeys(name for item in self.candidates for name in item.subjects))

    @property
    def path(self) -> str:
        [first, *_] = self.candidates
        return first.path

    @property
    def number(self) -> int:
        return min(item.number for item in self.candidates)

    @property
    def asks(self) -> str:
        asks = (
            REWRITE_ASKS[CandidateRule(item.rule)].format(names=describe_names(item.subjects))
            for item in self.candidates
        )
        return '; '.join(asks)

    def shares_test(self, candidate: Finding) -> bool:
        return candidate.path == self.path and not set(self.names).isdisjoint(candidate.subjects)


def group_rewrites(candidates: Iterable[Finding]) -> list[RewriteGroup]:
    groups: list[RewriteGroup] = []
    for candidate in candidates:
        joined = [group for group in groups if group.shares_test(candidate)]
        members = (*chain.from_iterable(group.candidates for group in joined), candidate)
        groups = [group for group in groups if group not in joined]
        groups.append(RewriteGroup(candidates=members))
    return groups


def name_tests(candidates: Iterable[Finding]) -> frozenset[tuple[str, str]]:
    return frozenset((item.path, name) for item in candidates for name in item.subjects)


def drop_subjects(candidate: Finding, dropped: frozenset[tuple[str, str]]) -> Finding:
    subjects = tuple(name for name in candidate.subjects if (candidate.path, name) not in dropped)
    return msgspec.structs.replace(candidate, subjects=subjects)


def settle_overlaps(picked: Sequence[Finding]) -> list[Finding]:
    replaced = name_tests(item for item in picked if CandidateRule(item.rule).is_replacement)
    dead = [item for item in picked if item.rule == CandidateRule.DEAD_WEIGHT]
    deleted = name_tests(dead).difference(replaced)
    settled = (
        drop_subjects(item, deleted if CandidateRule(item.rule).is_repair else frozenset())
        for item in picked
        if item not in dead
    )
    kept_dead = (drop_subjects(item, replaced) for item in dead)
    return [item for item in chain(kept_dead, settled) if item.subjects]
