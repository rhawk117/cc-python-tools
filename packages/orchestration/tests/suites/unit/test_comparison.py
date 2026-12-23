from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.services.value.report import CampaignSummary, MutantOutcome
from worker_orchestration.schemas.upgrade import (
    LockedTest,
    MeasuredSuite,
    ModuleMeasure,
    SuiteWeight,
    UpgradeState,
)
from worker_orchestration.services.suites.comparison import SuiteAfter, SuiteComparison
from worker_orchestration.services.suites.suite_run import SuiteRun
from worker_orchestration.services.suites.worth import NamedTest

if TYPE_CHECKING:
    from collections.abc import Mapping

LOCKED = LockedTest(path='tests/test_a.py', name='test_bug', reason='marked', digest='same')
LOCKED_TEST = NamedTest(path=LOCKED.path, name=LOCKED.name)
labels = st.frozensets(st.sampled_from(('line 1: a', 'line 2: b', 'line 3: c')))
line_counts = st.integers(min_value=0, max_value=5_000)
durations = st.floats(min_value=0, max_value=1_000, allow_nan=False)


def measure_module(caught: frozenset[str], survivors: frozenset[str]) -> MeasuredSuite:
    summary = CampaignSummary(
        mutants=len(caught | survivors),
        killed=len(caught),
        timed_out=0,
        score=0.0,
        tests=(),
        survivors=tuple(sorted(survivors)),
        outcomes=tuple(
            MutantOutcome(label=label, killed_by=()) for label in sorted(caught | survivors)
        ),
    )
    measure = ModuleMeasure(tests=('tests/test_a.py',), max_mutants=60, summary=summary)
    return MeasuredSuite(modules={'src/a.py': measure})


def compare_weights(before: SuiteWeight, after: SuiteWeight, allowed_lines: int = 0) -> list[str]:
    comparison = SuiteComparison(
        state=UpgradeState(before=before, allowed_lines=allowed_lines),
        before=MeasuredSuite(),
        after=SuiteAfter(
            run=SuiteRun(seconds=after.seconds),
            weight=after,
            digests={},
            measured=MeasuredSuite(),
        ),
    )
    return comparison.list_problems()


def compare_locks(digests: Mapping[NamedTest, str]) -> list[str]:
    weight = SuiteWeight(lines=1, seconds=1.0)
    comparison = SuiteComparison(
        state=UpgradeState(before=weight, locked=(LOCKED,)),
        before=MeasuredSuite(),
        after=SuiteAfter(
            run=SuiteRun(seconds=1.0), weight=weight, digests=digests, measured=MeasuredSuite()
        ),
    )
    return comparison.list_problems()


class TestWeight:
    @given(lines=line_counts, growth=line_counts, allowed=line_counts)
    @example(lines=10, growth=5, allowed=5).via('at-limit')
    @example(lines=10, growth=6, allowed=5).via('one-over-limit')
    def test_lines_may_grow_only_as_far_as_approved(
        self, *, lines: int, growth: int, allowed: int
    ) -> None:
        before = SuiteWeight(lines=lines, seconds=1.0)
        after = SuiteWeight(lines=lines + growth, seconds=1.0)
        assert bool(compare_weights(before, after, allowed)) == (growth > allowed)

    @given(seconds=durations, slower=st.floats(min_value=0, max_value=4.9, allow_nan=False))
    def test_a_few_seconds_are_never_too_slow(self, *, seconds: float, slower: float) -> None:
        before = SuiteWeight(lines=1, seconds=seconds)
        assert not compare_weights(before, SuiteWeight(lines=1, seconds=seconds + slower))

    @given(seconds=durations)
    def test_a_fifth_more_time_is_too_slow_for_a_long_suite(self, *, seconds: float) -> None:
        before = SuiteWeight(lines=1, seconds=100 + seconds)
        after = SuiteWeight(lines=1, seconds=before.seconds * 1.2)
        assert compare_weights(before, after)


class TestFaults:
    @given(caught_before=labels, caught_after=labels)
    def test_every_fault_no_longer_caught_is_named(
        self, *, caught_before: frozenset[str], caught_after: frozenset[str]
    ) -> None:
        every_label = caught_before | caught_after
        weight = SuiteWeight(lines=1, seconds=1.0)
        comparison = SuiteComparison(
            state=UpgradeState(before=weight),
            before=measure_module(caught_before, every_label - caught_before),
            after=SuiteAfter(
                run=SuiteRun(seconds=1.0),
                weight=weight,
                digests={},
                measured=measure_module(caught_after, every_label - caught_after),
            ),
        )
        lost = {
            problem.removeprefix('no longer caught: src/a.py ')
            for problem in comparison.list_problems()
        }
        assert lost == caught_before - caught_after


class TestLocks:
    @pytest.fixture
    def edited_problems(self) -> list[str]:
        return compare_locks({LOCKED_TEST: 'other'})

    def test_an_unchanged_locked_test_is_fine(self) -> None:
        assert not compare_locks({LOCKED_TEST: 'same'})

    def test_an_edited_locked_test_is_reported(self, edited_problems: list[str]) -> None:
        [problem] = edited_problems
        assert problem.startswith('regression test edited')

    def test_a_missing_locked_test_is_reported(self) -> None:
        [problem] = compare_locks({})
        assert problem.startswith('regression test gone')
