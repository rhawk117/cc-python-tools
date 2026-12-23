from collections import Counter
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.core.exception import UnfinishedSliceError
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.schemas.suite_options import SuiteOptions
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.plans.policy import PlanPolicy
from worker_orchestration.services.suites.planning import PropertyPlacement, UpgradePlanner
from worker_orchestration.testing.findings import create_record

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.plans import PlannedWork

TEST_PATH = 'tests/unit/test_a.py'
TRACKED = frozenset({'src/pkg/a.py', TEST_PATH})
test_names = st.lists(
    st.from_regex(r'test_[a-z]{1,6}', fullmatch=True),
    min_size=1,
    max_size=10,
    unique=True,
)


def draft_candidate(rule: str, path: str, subjects: tuple[str, ...]) -> FindingDraft:
    return FindingDraft(
        source='suite-audit',
        path=path,
        line=1,
        rule=rule,
        severity='warning',
        message=f'{rule} candidate',
        subjects=subjects,
    )


def plan_candidates(record: FindingsRecord) -> PlannedWork:
    placement = PropertyPlacement(
        test_paths=record.test_paths,
        module_locator=ModuleLocator(tracked_paths=TRACKED, test_paths=record.test_paths),
        test_sources={TEST_PATH: 'from pkg.a import encode\n'},
    )
    return UpgradePlanner(test_placement=placement).create_upgrade_plan(record.findings)


def dead_weight_record(names: list[str]) -> FindingsRecord:
    return create_record(draft_candidate('dead-weight', TEST_PATH, (name,)) for name in names)


class TestUpgradePlanner:
    candidates = st.sampled_from((
        draft_candidate('dead-weight', TEST_PATH, ('test_a',)),
        draft_candidate('example-cluster', TEST_PATH, ('test_a', 'test_b')),
        draft_candidate('round-trip', 'src/pkg/a.py', ('encode', 'decode')),
        draft_candidate('property', 'src/pkg/a.py', ('encode',)),
        draft_candidate('state-machine', 'src/pkg/a.py', ('Cart', 'add', 'remove')),
    ))

    @pytest.fixture
    def round_trip_record(self) -> FindingsRecord:
        return create_record([draft_candidate('round-trip', 'src/pkg/a.py', ('encode', 'decode'))])

    @given(names=test_names)
    def test_deletions_come_in_small_batches(self, *, names: list[str]) -> None:
        plan = plan_candidates(dead_weight_record(names))
        oversized = {
            item.name
            for item in plan.slices
            if len(item.findings) > SuiteOptions().deletion_batch_size
        }
        assert not oversized

    @given(names=test_names)
    def test_every_dead_test_is_deleted_once(self, *, names: list[str]) -> None:
        plan = plan_candidates(dead_weight_record(names))
        deleted = Counter(line for item in plan.slices for line in item.findings)
        assert sum(deleted.values()) == len(names)

    @given(names=test_names)
    def test_slices_on_one_file_run_one_after_another(self, *, names: list[str]) -> None:
        plan = plan_candidates(dead_weight_record(names))
        assert not PlanPolicy(plan=plan).get_plan_issues()

    @given(names=test_names)
    def test_a_rewrite_replaces_deleting_its_tests(self, *, names: list[str]) -> None:
        drafts = [draft_candidate('dead-weight', TEST_PATH, (name,)) for name in names]
        drafts.append(draft_candidate('example-cluster', TEST_PATH, tuple(names)))
        plan = plan_candidates(create_record(drafts))
        agents = {item.name.partition('-')[0] for item in plan.slices}
        assert agents == {'rewrite'}

    @given(names=test_names, rule=st.sampled_from(('weak-test', 'brittle-test', 'slow-test')))
    def test_a_dead_test_is_deleted_and_not_repaired(self, *, names: list[str], rule: str) -> None:
        drafts = [draft_candidate('dead-weight', TEST_PATH, (name,)) for name in names]
        drafts.append(draft_candidate(rule, TEST_PATH, (*names, 'test_alive')))
        plan = plan_candidates(create_record(drafts))
        [rewrite] = [item for item in plan.slices if item.name.startswith('rewrite')]
        mentioned = set(rewrite.behavior.replace(',', '').split())
        assert mentioned.isdisjoint(names)

    @given(first=test_names, second=test_names)
    def test_rewrites_that_share_a_test_become_one_slice(
        self, *, first: list[str], second: list[str]
    ) -> None:
        drafts = [
            draft_candidate('slow-test', TEST_PATH, tuple(first)),
            draft_candidate('example-cluster', TEST_PATH, tuple(second)),
        ]
        plan = plan_candidates(create_record(drafts))
        assert len(plan.slices) == 1 + set(first).isdisjoint(second)

    def test_claims_are_left_for_the_orchestrator(self, round_trip_record: FindingsRecord) -> None:
        issues = PlanPolicy(plan=plan_candidates(round_trip_record)).get_plan_issues()
        assert {type(issue) for issue in issues} == {UnfinishedSliceError}

    def test_a_new_property_lands_beside_the_tests_of_its_module(
        self, round_trip_record: FindingsRecord
    ) -> None:
        [work_slice] = plan_candidates(round_trip_record).slices
        [test_file] = work_slice.files
        assert test_file == 'tests/unit/test_a_properties.py'

    @given(candidate=candidates)
    def test_every_candidate_goes_to_hypothetically(self, *, candidate: FindingDraft) -> None:
        [work_slice] = plan_candidates(create_record([candidate])).slices
        assert work_slice.agent == 'hypothetically'
