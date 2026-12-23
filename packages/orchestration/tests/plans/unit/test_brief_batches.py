from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from typing import TYPE_CHECKING

import msgspec
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.services.plans.briefs import BriefWriter
from worker_orchestration.services.plans.graph import SliceGraph
from worker_orchestration.testing.plans import create_plan, create_slice, ordered_plans

if TYPE_CHECKING:
    from worker_orchestration.schemas.plans import PlannedWork


@dataclass(slots=True, kw_only=True, frozen=True)
class Batch:
    plan: PlannedWork
    names: tuple[str, ...]

    @property
    def distinct_names(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(self.names))

    def find_waited_on(self) -> dict[str, set[str]]:
        waited_on: dict[str, set[str]] = {}
        for work_slice in self.plan.slices:
            through_others = (waited_on[name] for name in work_slice.after)
            waited_on[work_slice.name] = set(work_slice.after).union(*through_others)
        return waited_on

    def render(self, base_commit: str | None = None) -> str:
        slices_by_name = {work_slice.name: work_slice for work_slice in self.plan.slices}
        named_slices = [slices_by_name[name] for name in self.names]
        ordered_slices = SliceGraph(plan=self.plan).order_slices(named_slices)
        assert isinstance(ordered_slices, list)
        return BriefWriter(plan=self.plan).render_briefs(ordered_slices, base_commit)

    def split_sections(self) -> list[tuple[str, str]]:
        sections = f'\n\n{self.render()}'.split('\n\n# ')[1:]
        return [(name, body) for name, _, body in (part.partition('\n') for part in sections)]

    def list_headings(self) -> list[str]:
        return [name for name, _ in self.split_sections()]


@st.composite
def batches(draw: st.DrawFn) -> Batch:
    plan = draw(ordered_plans())
    known_names = [work_slice.name for work_slice in plan.slices]
    names = draw(st.lists(st.sampled_from(known_names), min_size=1, max_size=10))
    return Batch(plan=plan, names=tuple(names))


def create_chained_batch(*names: str) -> Batch:
    first = create_slice('first', ['src/pkg/first.py'])
    second = msgspec.structs.replace(
        create_slice('second', ['src/pkg/second.py']), after=('first',)
    )
    third = msgspec.structs.replace(create_slice('third', ['src/pkg/third.py']), after=('second',))
    other = create_slice('other', ['src/pkg/other.py'])
    return Batch(plan=create_plan([first, second, third, other]), names=names)


class TestBatchSections:
    @given(batch=batches())
    @example(batch=create_chained_batch('other', 'other')).via('a name given twice')
    def test_each_named_slice_appears_once(self, *, batch: Batch) -> None:
        assert Counter(batch.list_headings()) == Counter(batch.distinct_names)

    @given(batch=batches())
    def test_each_heading_holds_the_brief_of_its_slice(self, *, batch: Batch) -> None:
        misplaced = {
            name
            for name, body in batch.split_sections()
            if f'Done when: the tests for {name} pass' not in body
        }
        assert not misplaced


class TestBatchOrder:
    @given(batch=batches())
    @example(batch=create_chained_batch('second', 'first')).via('waits directly')
    @example(batch=create_chained_batch('third', 'first')).via('waits through an unnamed slice')
    def test_no_slice_comes_before_one_it_waits_on(self, *, batch: Batch) -> None:
        waited_on = batch.find_waited_on()
        too_early = {
            (earlier, later)
            for earlier, later in combinations(batch.list_headings(), 2)
            if later in waited_on[earlier]
        }
        assert not too_early

    @given(batch=batches())
    @example(batch=create_chained_batch('other', 'first')).via('two unrelated slices')
    @example(batch=create_chained_batch('third', 'other', 'first')).via('one unrelated, one moved')
    def test_slices_keep_the_given_order_unless_one_has_more_to_wait_for(
        self, *, batch: Batch
    ) -> None:
        waited_on = batch.find_waited_on()
        named = set(batch.names)
        headings = batch.list_headings()
        swapped = {
            (earlier, later)
            for earlier, later in combinations(batch.distinct_names, 2)
            if waited_on[earlier] & named <= waited_on[later] & named
            and headings.index(earlier) > headings.index(later)
        }
        assert not swapped


class TestBatchOpening:
    base_commits = st.none() | st.from_regex(r'[0-9a-f]{40}', fullmatch=True)
    setup_commands = st.lists(
        st.from_regex(r'make setup-[a-z]{1,8}', fullmatch=True), max_size=3, unique=True
    )

    @given(batch=batches(), base_commit=base_commits, commands=setup_commands)
    @example(batch=create_chained_batch('first'), base_commit=None, commands=[]).via('neither')
    @example(batch=create_chained_batch('first'), base_commit='0' * 40, commands=[]).via(
        'a commit without setup commands'
    )
    @example(batch=create_chained_batch('first'), base_commit=None, commands=['make sync']).via(
        'setup commands before the first commit'
    )
    def test_the_base_commit_and_setup_commands_open_the_output(
        self, *, batch: Batch, base_commit: str | None, commands: list[str]
    ) -> None:
        plan = msgspec.structs.replace(batch.plan, setup_commands=tuple(commands))
        rendered = Batch(plan=plan, names=batch.names).render(base_commit)
        commit_section = [f'Base commit: {base_commit}'] if base_commit else []
        listed = ''.join(f'\n- {command}' for command in commands)
        setup_section = [f'Setup commands:{listed}'] if commands else []
        opening = rendered[: rendered.index('# ')]
        assert opening == ''.join(f'{section}\n\n' for section in (*commit_section, *setup_section))
