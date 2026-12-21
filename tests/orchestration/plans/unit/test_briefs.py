from typing import TYPE_CHECKING

from hypothesis import given
from worker_orchestration.plans.briefs import BriefWriter

from tests.orchestration.support.plans import ordered_plans

if TYPE_CHECKING:
    from worker_orchestration.plans.domain import WorkPlan


class TestBriefWriter:
    @given(plan=ordered_plans())
    def test_a_brief_names_every_file_of_its_slice(self, *, plan: WorkPlan) -> None:
        brief_writer = BriefWriter(plan=plan)
        unnamed = {
            (work_slice.name, path)
            for work_slice in plan.slices
            for path in work_slice.files
            if path not in brief_writer.render_brief(work_slice)
        }
        assert not unnamed

    @given(plan=ordered_plans())
    def test_a_brief_states_how_to_tell_it_is_done(self, *, plan: WorkPlan) -> None:
        brief_writer = BriefWriter(plan=plan)
        missing = {
            work_slice.name
            for work_slice in plan.slices
            if work_slice.done_when not in brief_writer.render_brief(work_slice)
        }
        assert not missing
