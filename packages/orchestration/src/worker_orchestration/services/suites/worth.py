"""Dead weight from mutation runs: tests a suite can lose and still catch every fault.

Each report is test-harness's summary for one source module; it lists every mutant with the
tests that killed it. Tests are named by junit as `dotted.module.Class::test[case]`, seen
from the project folder; the case is dropped and the module resolved against the suite's
test files, so a parametrized test is judged as one function.

Tests are judged together, not one at a time: two tests that only catch each other's
faults are not both dead. The search takes tests from fewest kills to most and marks one
dead only when every mutant it kills still has a killer among the tests not yet marked,
so deleting any set of the tests it marks leaves every killed mutant killed. A killer
outside the suite's test files counts as a killer but is never marked, and a test that
pins a fixed bug is never marked.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import chain
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Self

from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.schemas.findings import FindingDraft

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from test_harness.services.value.report import CampaignSummary


@dataclass(slots=True, kw_only=True, frozen=True)
class NamedTest:
    path: str
    name: str


@dataclass(slots=True, kw_only=True, frozen=True)
class JunitName:
    classname: str
    function_name: str

    @classmethod
    def parse(cls, junit_name: str) -> Self:
        classname, _, case_name = junit_name.partition('::')
        function_name, _, _ = case_name.partition('[')
        return cls(classname=classname, function_name=function_name)

    def iter_identities(self) -> Iterator[NamedTest]:
        dotted_path = PurePosixPath(*self.classname.split('.'))
        for module in chain([dotted_path], dotted_path.parents):
            owners = dotted_path.relative_to(module).parts
            yield NamedTest(
                path=f'{module}.py', name='::'.join(chain(owners, [self.function_name]))
            )


@dataclass(slots=True, kw_only=True, frozen=True)
class DeadWeightSearch:
    killer_sets: Sequence[frozenset[NamedTest]]
    report_counts: Counter[NamedTest]
    kill_counts: Counter[NamedTest]

    @classmethod
    def of(
        cls,
        killer_sets: Sequence[frozenset[NamedTest]],
        report_counts: Counter[NamedTest],
    ) -> Self:
        return cls(
            killer_sets=killer_sets,
            report_counts=report_counts,
            kill_counts=Counter(chain.from_iterable(killer_sets)),
        )

    def rank_test(self, test: NamedTest) -> tuple[int, str, str]:
        return (self.kill_counts[test], test.path, test.name)

    def can_lose(self, test: NamedTest, marked: set[NamedTest]) -> bool:
        return all(
            killers.difference(marked, {test}) for killers in self.killer_sets if test in killers
        )

    def mark_dead_weight(self, candidates: Iterable[NamedTest]) -> list[NamedTest]:
        marked: set[NamedTest] = set()
        for test in sorted(candidates, key=self.rank_test):
            if self.can_lose(test, marked):
                marked.add(test)
        return sorted(marked, key=self.rank_test)

    def describe_weight(self, test: NamedTest) -> str:
        kills = self.kill_counts[test]
        if kills:
            return (
                f'{test.name}: every fault it catches ({kills}) stays caught without it '
                'and the other dead weight'
            )

        reports = self.report_counts[test]
        return f'{test.name} catches none of the faults planted in {reports} module(s)'

    def draft_dead_weight(self, test: NamedTest) -> FindingDraft:
        return FindingDraft(
            source='suite-audit',
            path=test.path,
            line=1,
            rule=CandidateRule.DEAD_WEIGHT,
            severity='warning',
            message=self.describe_weight(test),
            subjects=(test.name,),
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class WorthLedger:
    test_paths: frozenset[str]
    regression_tests: frozenset[NamedTest]
    project_folder: str = ''

    def place_identity(self, identity: NamedTest) -> NamedTest:
        placed = PurePosixPath(self.project_folder).joinpath(identity.path)
        return NamedTest(path=placed.as_posix(), name=identity.name)

    def identify_test(self, junit_name: str) -> NamedTest | None:
        identities = map(self.place_identity, JunitName.parse(junit_name).iter_identities())
        return next(
            (identity for identity in identities if identity.path in self.test_paths),
            None,
        )

    def identify_killer(self, junit_name: str) -> NamedTest:
        return self.identify_test(junit_name) or NamedTest(path='', name=junit_name)

    def collect_killer_sets(
        self, summaries: Iterable[CampaignSummary]
    ) -> list[frozenset[NamedTest]]:
        outcomes = chain.from_iterable(summary.outcomes for summary in summaries)
        return [
            frozenset(map(self.identify_killer, outcome.killed_by))
            for outcome in outcomes
            if outcome.killed_by
        ]

    def count_reports(self, summaries: Iterable[CampaignSummary]) -> Counter[NamedTest]:
        reported = chain.from_iterable(
            {self.identify_test(worth.test) for worth in summary.tests} for summary in summaries
        )
        return Counter(filter(None, reported))

    def is_judged(self, test: NamedTest) -> bool:
        return test.path in self.test_paths and test not in self.regression_tests

    def draft_dead_weight(self, summaries: Sequence[CampaignSummary]) -> list[FindingDraft]:
        report_counts = self.count_reports(summaries)
        search = DeadWeightSearch.of(self.collect_killer_sets(summaries), report_counts)
        candidates = filter(self.is_judged, report_counts)
        return list(map(search.draft_dead_weight, search.mark_dead_weight(candidates)))
