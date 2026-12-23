from itertools import chain
from typing import TYPE_CHECKING

import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.services.value.report import CampaignSummary, MutantOutcome, WorthOfTest
from worker_orchestration.services.suites.worth import NamedTest, WorthLedger

if TYPE_CHECKING:
    from collections.abc import Sequence

TEST_PATH = 'tests/unit/test_a.py'
LEDGER = WorthLedger(test_paths=frozenset({TEST_PATH}), regression_tests=frozenset())
junit_names = st.sampled_from(tuple(f'tests.unit.test_a::test_{name}' for name in 'abcde'))
killer_sets = st.lists(st.frozensets(junit_names, max_size=3), min_size=1, max_size=12)
segments = st.from_regex(r'[a-z][a-z0-9_]{0,6}', fullmatch=True)
class_names = st.from_regex(r'Test[A-Z][a-z]{0,6}', fullmatch=True)


def create_summary(
    killers: Sequence[frozenset[str]], idle_tests: Sequence[str] = ()
) -> CampaignSummary:
    named = sorted(set(chain(chain.from_iterable(killers), idle_tests)))
    return CampaignSummary(
        mutants=len(killers),
        killed=sum(map(bool, killers)),
        timed_out=0,
        score=0.0,
        tests=tuple(WorthOfTest(test=name, kills=0, unique_kills=0) for name in named),
        survivors=(),
        outcomes=tuple(
            MutantOutcome(label=f'line {line}', killed_by=tuple(sorted(tests)))
            for line, tests in enumerate(killers, 1)
        ),
    )


def mark_dead(summaries: Sequence[CampaignSummary]) -> set[str]:
    drafts = LEDGER.draft_dead_weight(summaries)
    return {name for draft in drafts for name in draft.subjects}


def name_function(junit_name: str) -> str:
    _, _, case_name = junit_name.partition('::')
    function_name, _, _ = case_name.partition('[')
    return function_name


class TestDeadWeight:
    @pytest.fixture
    def regression_ledger(self) -> WorthLedger:
        return WorthLedger(
            test_paths=frozenset({TEST_PATH}),
            regression_tests=frozenset({NamedTest(path=TEST_PATH, name='test_idle')}),
        )

    @pytest.mark.regression
    @given(killers=killer_sets)
    @example(
        killers=[
            frozenset({
                'tests.unit.test_a::test_a[1]',
                'tests.unit.test_a::test_a[2]',
                'tests.unit.test_a::test_a[3]',
            })
        ]
    ).via('cases of one test that only catch each other')
    @example(killers=[frozenset({'tests.unit.test_a::test_a', 'tests.unit.test_a::test_b'})]).via(
        'two identical tests'
    )
    def test_deleting_all_dead_weight_leaves_every_fault_caught(
        self, *, killers: list[frozenset[str]]
    ) -> None:
        dead = mark_dead([create_summary(killers)])
        uncaught = [
            tests for tests in killers if tests and set(map(name_function, tests)).issubset(dead)
        ]
        assert not uncaught

    @given(killers=killer_sets)
    def test_a_sole_killer_is_never_dead(self, *, killers: list[frozenset[str]]) -> None:
        sole_killers = {
            name_function(test) for tests in killers if len(tests) == 1 for test in tests
        }
        assert sole_killers.isdisjoint(mark_dead([create_summary(killers)]))

    def test_a_test_that_catches_nothing_is_dead(self) -> None:
        summary = create_summary(
            [frozenset({'tests.unit.test_a::test_a'})], ['tests.unit.test_a::test_idle']
        )
        assert mark_dead([summary]) == {'test_idle'}

    def test_a_killer_outside_the_suite_still_covers(self) -> None:
        summary = create_summary([
            frozenset({'tests.unit.test_a::test_a', 'tests.other.test_b::test_b'})
        ])
        assert mark_dead([summary]) == {'test_a'}

    def test_a_regression_test_is_kept(self, regression_ledger: WorthLedger) -> None:
        summary = create_summary([], ['tests.unit.test_a::test_idle'])
        assert not regression_ledger.draft_dead_weight([summary])


class TestJunitNames:
    @given(
        folders=st.lists(segments, min_size=1, max_size=3),
        owner=st.none() | class_names,
        test_name=segments,
        case=st.none() | segments,
    )
    def test_a_junit_name_resolves_to_its_file_and_function(
        self, *, folders: list[str], owner: str | None, test_name: str, case: str | None
    ) -> None:
        module_path = '/'.join(folders) + '/test_module.py'
        owners = list(filter(None, [owner]))
        classname = '.'.join(chain(folders, ['test_module'], owners))
        case_suffix = f'[{case}]' if case is not None else ''
        ledger = WorthLedger(test_paths=frozenset({module_path}), regression_tests=frozenset())
        identity = ledger.identify_test(f'{classname}::test_{test_name}{case_suffix}')
        expected_name = '::'.join(chain(owners, [f'test_{test_name}']))
        assert identity == NamedTest(path=module_path, name=expected_name)
