from itertools import product
from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.schemas.plans import PlannedWork
from worker_orchestration.services.plans.briefs import BriefWriter
from worker_orchestration.testing.plans import ordered_plans

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.schemas.plans import WorkSlice

check_commands = st.from_regex(r'uv run [a-z]{1,8}', fullmatch=True)
contract_paths = st.from_regex(r'docs/[a-z]{1,8}\.md', fullmatch=True)


@st.composite
def plans_with_choices(draw: st.DrawFn) -> PlannedWork:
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
    def find_unstated_texts(
        self, plan: PlannedWork, expected: Iterable[tuple[WorkSlice, str]]
    ) -> set[tuple[str, str]]:
        brief_writer = BriefWriter(plan=plan)
        return {
            (work_slice.name, text)
            for work_slice, text in expected
            if text not in brief_writer.render_brief(work_slice)
        }

    @given(plan=ordered_plans())
    def test_a_brief_names_every_file_of_its_slice(self, *, plan: PlannedWork) -> None:
        files = ((work_slice, path) for work_slice in plan.slices for path in work_slice.files)
        assert not self.find_unstated_texts(plan, files)

    @given(plan=ordered_plans())
    def test_a_brief_states_how_to_tell_it_is_done(self, *, plan: PlannedWork) -> None:
        checks = ((work_slice, work_slice.done_when) for work_slice in plan.slices)
        assert not self.find_unstated_texts(plan, checks)

    @given(plan=plans_with_choices())
    def test_a_brief_states_the_convention_choice(self, *, plan: PlannedWork) -> None:
        choices = product(plan.slices, [f'Conventions: {plan.conventions}.'])
        assert not self.find_unstated_texts(plan, choices)

    @given(plan=plans_with_choices())
    def test_a_brief_lists_every_check_command(self, *, plan: PlannedWork) -> None:
        commands = product(plan.slices, plan.check_commands)
        assert not self.find_unstated_texts(plan, commands)

    @given(plan=plans_with_choices())
    def test_a_brief_names_the_contract_file(self, *, plan: PlannedWork) -> None:
        contracts = product(plan.slices, [f'Contract file: {plan.contract_file}.'])
        assert not self.find_unstated_texts(plan, contracts)

    @given(plan=ordered_plans())
    def test_a_plan_without_a_recorded_choice_says_so(self, *, plan: PlannedWork) -> None:
        choices = product(plan.slices, ['Conventions: no choice recorded.'])
        assert not self.find_unstated_texts(plan, choices)


class TestPlanWithoutChoices:
    def test_a_plan_written_before_the_choices_still_loads(self) -> None:
        content = b'goal: Exercise the plan tools.\nslices: []\n'
        plan = msgspec.yaml.decode(content, type=PlannedWork)
        assert plan.conventions is None
        assert not plan.check_commands
        assert not plan.stages
        assert plan.contract_file is None
