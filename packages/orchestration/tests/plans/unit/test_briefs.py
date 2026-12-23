from itertools import product
from pathlib import Path
from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.schemas.plans import PlannedWork, WorkSlice
from worker_orchestration.services.plans.briefs import BriefWriter
from worker_orchestration.testing.plans import ordered_plans, slice_names, source_paths

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

check_commands = st.from_regex(r'uv run [a-z]{1,8}', fullmatch=True)
contract_paths = st.from_regex(r'docs/[a-z]{1,8}\.md', fullmatch=True)
repository_roots = st.from_regex(r'/repos/[a-z]{1,8}', fullmatch=True).map(Path)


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
        self,
        plan: PlannedWork,
        expected: Iterable[tuple[WorkSlice, str]],
        *,
        root: Path | None = None,
    ) -> set[tuple[str, str]]:
        brief_writer = BriefWriter(plan=plan, root=root)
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

    @given(plan=plans_with_choices(), root=repository_roots)
    def test_a_brief_names_a_contract_file_of_the_plan_from_the_root(
        self, *, plan: PlannedWork, root: Path
    ) -> None:
        contracts = product(plan.slices, [f'Contract file: {root}/{plan.contract_file}.'])
        assert not self.find_unstated_texts(plan, contracts, root=root)

    @given(plan=plans_with_choices(), root=repository_roots, folder=repository_roots)
    def test_a_brief_keeps_an_absolute_contract_path(
        self, *, plan: PlannedWork, root: Path, folder: Path
    ) -> None:
        contract = f'{folder}/contract.md'
        rewritten = msgspec.structs.replace(plan, contract_file=contract)
        contracts = product(rewritten.slices, [f'Contract file: {contract}.'])
        assert not self.find_unstated_texts(rewritten, contracts, root=root)

    @given(plan=ordered_plans())
    def test_a_plan_without_a_recorded_choice_says_so(self, *, plan: PlannedWork) -> None:
        choices = product(plan.slices, ['Conventions: no choice recorded.'])
        assert not self.find_unstated_texts(plan, choices)


def render_sections(
    plan: PlannedWork, work_slice: WorkSlice, *, tools_folder: Path | None = None
) -> list[str]:
    brief_writer = BriefWriter(plan=plan, tools_folder=tools_folder)
    return brief_writer.render_brief(work_slice).split('\n\n')


class TestBriefCommands:
    repository_heading = 'Repository tests, run these as well, whatever files changed'
    behavior_heading = 'Behavior commands, their output must not change'
    repository_tests = st.lists(
        st.from_regex(r'make repo-[a-z]{1,8}', fullmatch=True), min_size=1, max_size=4, unique=True
    )
    behavior_commands = st.lists(
        st.from_regex(r'bin/show [a-z]{1,8}', fullmatch=True), min_size=1, max_size=4, unique=True
    )
    plans = st.builds(
        PlannedWork,
        goal=st.just('Exercise the plan tools.'),
        slices=st.just(()),
        repository_tests=repository_tests,
        behavior_commands=behavior_commands,
    )
    plans_without_commands = st.builds(
        PlannedWork, goal=st.just('Exercise the plan tools.'), slices=st.just(())
    )
    implementation_slices = st.builds(
        WorkSlice,
        name=slice_names,
        agent=st.just('pip-squeak'),
        files=st.lists(source_paths, min_size=1, max_size=3),
        behavior=st.just('Do the part.'),
        done_when=st.just('The tests pass.'),
    )
    test_slices = st.builds(
        WorkSlice,
        name=slice_names,
        agent=st.just('hypothetically'),
        files=st.lists(source_paths, min_size=1, max_size=3),
        behavior=st.just('Test the part.'),
        done_when=st.just('The tests pass.'),
        module=source_paths,
    )
    any_slices = st.one_of(implementation_slices, test_slices)

    def format_section(self, heading: str, commands: Sequence[str]) -> str:
        return '\n'.join([f'{heading}:', *(f'- {command}' for command in commands)])

    @given(plan=plans, work_slice=any_slices)
    def test_every_brief_lists_each_repository_test(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        section = self.format_section(self.repository_heading, plan.repository_tests)
        assert section in render_sections(plan, work_slice)

    @given(plan=plans, work_slice=implementation_slices)
    def test_an_implementation_brief_lists_each_behavior_command(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        section = self.format_section(self.behavior_heading, plan.behavior_commands)
        assert section in render_sections(plan, work_slice)

    @given(plan=plans, work_slice=test_slices)
    def test_a_test_brief_states_no_behavior_command(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        brief = BriefWriter(plan=plan).render_brief(work_slice)
        texts = (self.behavior_heading, *plan.behavior_commands)
        assert not {text for text in texts if text in brief}

    @given(plan=plans_without_commands, work_slice=any_slices)
    def test_empty_command_lists_add_no_heading(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        brief = BriefWriter(plan=plan).render_brief(work_slice)
        headings = (self.repository_heading, self.behavior_heading)
        assert not {heading for heading in headings if heading in brief}


class TestBriefSections:
    tools_folders = st.from_regex(r'/opt/[a-z]{1,8}/bin', fullmatch=True).map(Path)
    plans_without_stages = TestBriefCommands.plans_without_commands
    plans_with_stages = st.builds(
        PlannedWork,
        goal=st.just('Exercise the plan tools.'),
        slices=st.just(()),
        stages=st.lists(
            st.sampled_from(('contract', 'build', 'tests', 'review')), min_size=1, unique=True
        ),
    )
    bare_test_slices = st.builds(
        WorkSlice,
        name=slice_names,
        agent=st.just('hypothetically'),
        files=st.lists(source_paths, min_size=1, max_size=3),
        behavior=st.just('Test the part.'),
        done_when=st.just('The tests pass.'),
    )
    named_test_slices = st.builds(
        WorkSlice,
        name=slice_names,
        agent=st.just('hypothetically'),
        files=st.lists(source_paths, min_size=1, max_size=3),
        behavior=st.just('Test the part.'),
        done_when=st.just('The tests pass.'),
        module=source_paths,
        tests=st.lists(source_paths, min_size=1, max_size=3, unique=True),
    )

    @given(
        plan=plans_with_stages,
        work_slice=TestBriefCommands.any_slices,
        tools_folder=tools_folders,
    )
    def test_a_brief_names_the_plugin_tools_folder(
        self, *, plan: PlannedWork, work_slice: WorkSlice, tools_folder: Path
    ) -> None:
        section = f'Plugin tools: {tools_folder} (idiom-check, test-harness).'
        assert section in render_sections(plan, work_slice, tools_folder=tools_folder)

    @given(plan=plans_with_stages, work_slice=TestBriefCommands.any_slices)
    def test_a_brief_without_a_tools_folder_names_no_plugin_tools(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        sections = render_sections(plan, work_slice)
        assert not {section for section in sections if section.startswith('Plugin tools')}

    @given(plan=plans_with_stages, work_slice=TestBriefCommands.any_slices)
    def test_a_brief_states_the_agreed_stages_in_order(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        section = f'Agreed stages: {", ".join(plan.stages)}.'
        assert section in render_sections(plan, work_slice)

    @given(plan=plans_without_stages, work_slice=TestBriefCommands.any_slices)
    def test_a_plan_without_stages_states_none(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        sections = render_sections(plan, work_slice)
        assert not {section for section in sections if section.startswith('Agreed stages')}

    @given(plan=plans_without_stages, work_slice=bare_test_slices)
    def test_a_test_brief_says_what_it_has_no_name_for(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        section = 'Module: not named. Existing tests: none yet.'
        assert section in render_sections(plan, work_slice)

    @given(plan=plans_without_stages, work_slice=named_test_slices)
    def test_a_test_brief_names_its_module_and_existing_tests(
        self, *, plan: PlannedWork, work_slice: WorkSlice
    ) -> None:
        section = f'Module: {work_slice.module}. Existing tests: {", ".join(work_slice.tests)}.'
        assert section in render_sections(plan, work_slice)


class TestPlanWithoutChoices:
    def test_a_plan_written_before_the_choices_still_loads(self) -> None:
        content = b'goal: Exercise the plan tools.\nslices: []\n'
        plan = msgspec.yaml.decode(content, type=PlannedWork)
        assert plan.conventions is None
        assert not plan.check_commands
        assert not plan.stages
        assert plan.contract_file is None
