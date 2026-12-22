from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.plans.briefs import BriefWriter
from worker_orchestration.plans.domain import WorkPlan

from tests.orchestration.support.plans import ordered_plans

if TYPE_CHECKING:
    from collections.abc import Sequence

check_commands = st.from_regex(r'uv run [a-z]{1,8}', fullmatch=True)
contract_paths = st.from_regex(r'docs/[a-z]{1,8}\.md', fullmatch=True)


@st.composite
def plans_with_choices(draw: st.DrawFn) -> WorkPlan:
    plan = draw(ordered_plans())
    commands: Sequence[str] = draw(st.lists(check_commands, min_size=1, max_size=3, unique=True))
    return msgspec.structs.replace(
        plan,
        conventions=draw(st.sampled_from(('project', 'plugin', 'plugin-where-silent'))),
        check_commands=tuple(commands),
        stages=('contract', 'build', 'tests', 'review'),
        contract_file=draw(contract_paths),
    )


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

    @given(plan=plans_with_choices())
    def test_a_brief_states_the_convention_choice(self, *, plan: WorkPlan) -> None:
        brief_writer = BriefWriter(plan=plan)
        missing = {
            work_slice.name
            for work_slice in plan.slices
            if f'Conventions: {plan.conventions}.' not in brief_writer.render_brief(work_slice)
        }
        assert not missing

    @given(plan=plans_with_choices())
    def test_a_brief_lists_every_check_command(self, *, plan: WorkPlan) -> None:
        brief_writer = BriefWriter(plan=plan)
        missing = {
            (work_slice.name, command)
            for work_slice in plan.slices
            for command in plan.check_commands
            if command not in brief_writer.render_brief(work_slice)
        }
        assert not missing

    @given(plan=plans_with_choices())
    def test_a_brief_names_the_contract_file(self, *, plan: WorkPlan) -> None:
        brief_writer = BriefWriter(plan=plan)
        missing = {
            work_slice.name
            for work_slice in plan.slices
            if f'Contract file: {plan.contract_file}.' not in brief_writer.render_brief(work_slice)
        }
        assert not missing

    @given(plan=ordered_plans())
    def test_a_plan_without_a_recorded_choice_says_so(self, *, plan: WorkPlan) -> None:
        brief_writer = BriefWriter(plan=plan)
        silent = {
            work_slice.name
            for work_slice in plan.slices
            if 'Conventions: no choice recorded.' not in brief_writer.render_brief(work_slice)
        }
        assert not silent


class TestPlanWithoutChoices:
    def test_a_plan_written_before_the_choices_still_loads(self) -> None:
        content = b'goal: Exercise the plan tools.\nslices: []\n'
        plan = msgspec.yaml.decode(content, type=WorkPlan)
        assert plan.conventions is None
        assert plan.check_commands == ()
        assert plan.stages == ()
        assert plan.contract_file is None
