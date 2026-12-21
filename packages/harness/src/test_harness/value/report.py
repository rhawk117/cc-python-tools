"""What each test is worth: the mutants it kills, the kills no other selected test makes,
and the mutants nothing kills. The JSON summary also lists every mutant with the tests that
killed it. Replay results list each fix commit with its verdict.
"""

from collections import Counter
from dataclasses import dataclass
from operator import attrgetter
from typing import TYPE_CHECKING

import msgspec

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from test_harness.value.campaign import MutantResult
    from test_harness.value.replay import ReplayResult


@dataclass(slots=True, kw_only=True, frozen=True)
class WorthOfTest:
    test: str
    kills: int
    unique_kills: int

    @property
    def rank(self) -> tuple[int, int, str]:
        return (-self.unique_kills, -self.kills, self.test)


@dataclass(slots=True, kw_only=True, frozen=True)
class MutantOutcome:
    label: str
    killed_by: tuple[str, ...]


def describe_outcome(result: MutantResult) -> MutantOutcome:
    return MutantOutcome(label=result.mutant.label, killed_by=tuple(sorted(result.killed_by)))


@dataclass(slots=True, kw_only=True, frozen=True)
class CampaignSummary:
    mutants: int
    killed: int
    timed_out: int
    score: float
    tests: tuple[WorthOfTest, ...]
    survivors: tuple[str, ...]
    outcomes: tuple[MutantOutcome, ...]


@dataclass(slots=True, kw_only=True, frozen=True)
class CampaignReport:
    results: Sequence[MutantResult]
    tests: frozenset[str]

    def summarize(self) -> CampaignSummary:
        kills = Counter(test for result in self.results for test in result.killed_by)
        sole_killers = (result.killed_by for result in self.results if len(result.killed_by) == 1)
        unique = Counter(test for killers in sole_killers for test in killers)
        worth = [
            WorthOfTest(test=test, kills=kills[test], unique_kills=unique[test])
            for test in self.tests | kills.keys()
        ]
        caught = [result for result in self.results if not result.survived]
        score = len(caught) / len(self.results) if self.results else 0.0
        return CampaignSummary(
            mutants=len(self.results),
            killed=len(caught),
            timed_out=sum(result.timed_out for result in self.results),
            score=score,
            tests=tuple(sorted(worth, key=attrgetter('rank'))),
            survivors=tuple(result.mutant.label for result in self.results if result.survived),
            outcomes=tuple(map(describe_outcome, self.results)),
        )

    def render_json(self) -> str:
        return msgspec.json.encode(self.summarize()).decode()

    def render_text(self) -> str:
        return '\n'.join(self.iter_text_lines(self.summarize()))

    def iter_text_lines(self, summary: CampaignSummary) -> Iterator[str]:
        yield (
            f'mutants: {summary.mutants}\tkilled: {summary.killed}'
            f'\ttimed out: {summary.timed_out}\tscore: {summary.score:.0%}'
        )
        yield 'kills\tunique\ttest'
        yield from (f'{item.kills}\t{item.unique_kills}\t{item.test}' for item in summary.tests)
        yield f'survivors ({len(summary.survivors)}):'
        yield from (f'\t{label}' for label in summary.survivors)


@dataclass(slots=True, kw_only=True, frozen=True)
class ReplayReport:
    results: Sequence[ReplayResult]

    @property
    def status_counts(self) -> Counter[str]:
        return Counter(result.status for result in self.results)

    def render_json(self) -> str:
        return msgspec.json.encode(list(self.results)).decode()

    def render_text(self) -> str:
        lines = [
            f'{result.commit.short_sha}\t{result.status}\t{result.commit.subject}'
            for result in self.results
        ]
        counts = sorted(self.status_counts.items())
        totals = ', '.join(f'{status}: {count}' for status, count in counts)
        return '\n'.join([*lines, totals or 'no commits replayed'])
