from collections import Counter
from itertools import chain
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.services.plans.scope import measure_scope
from worker_orchestration.testing.plans import ordered_plans, outside_paths

if TYPE_CHECKING:
    from worker_orchestration.schemas.plans import PlannedWork
    from worker_orchestration.services.plans.scope import ScopeReport


@st.composite
def changed_plans(draw: st.DrawFn) -> tuple[PlannedWork, set[str], ScopeReport]:
    plan = draw(ordered_plans())
    planned_changes = draw(st.sets(st.sampled_from(sorted(plan.planned_files))))
    outside_changes = draw(st.sets(outside_paths, max_size=3))
    changed_paths = planned_changes.union(outside_changes)
    work_slice = draw(st.none() | st.sampled_from(plan.slices))
    return plan, changed_paths, measure_scope(plan, changed_paths, work_slice)


class TestScopeReport:
    @given(case=changed_plans())
    def test_every_changed_path_lands_in_one_group(
        self, *, case: tuple[PlannedWork, set[str], ScopeReport]
    ) -> None:
        _, changed_paths, report = case
        grouped = chain(report.in_scope, report.other_slices, report.unexpected)
        assert Counter(grouped) == Counter(changed_paths)

    @given(case=changed_plans())
    def test_unexpected_paths_are_the_unplanned_changes(
        self, *, case: tuple[PlannedWork, set[str], ScopeReport]
    ) -> None:
        plan, changed_paths, report = case
        assert set(report.unexpected) == changed_paths.difference(plan.planned_files)

    @given(case=changed_plans())
    def test_a_report_strays_exactly_when_unplanned_files_changed(
        self, *, case: tuple[PlannedWork, set[str], ScopeReport]
    ) -> None:
        plan, changed_paths, report = case
        assert report.strayed == bool(changed_paths.difference(plan.planned_files))
