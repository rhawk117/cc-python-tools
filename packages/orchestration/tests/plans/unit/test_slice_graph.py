from collections import Counter
from itertools import cycle, islice
from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.core.exception import DependencyCycleError
from worker_orchestration.services.plans.graph import SliceGraph
from worker_orchestration.testing.plans import (
    create_plan,
    create_slice,
    ordered_plans,
    slice_names,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.plans import PlannedWork


class TestWaveSchedule:
    @given(plan=ordered_plans())
    def test_every_slice_runs_in_exactly_one_wave(self, *, plan: PlannedWork) -> None:
        waves = SliceGraph(plan=plan).schedule_waves()
        assert not isinstance(waves, DependencyCycleError)
        scheduled = Counter(work_slice.name for wave in waves for work_slice in wave)
        assert scheduled == Counter(plan.slice_names)

    @given(plan=ordered_plans())
    def test_dependencies_run_in_earlier_waves(self, *, plan: PlannedWork) -> None:
        waves = SliceGraph(plan=plan).schedule_waves()
        assert not isinstance(waves, DependencyCycleError)
        wave_numbers = {
            work_slice.name: number for number, wave in enumerate(waves) for work_slice in wave
        }
        late = {
            (work_slice.name, dependency)
            for work_slice in plan.slices
            for dependency in work_slice.after
            if wave_numbers[dependency] >= wave_numbers[work_slice.name]
        }
        assert not late

    @given(names=st.lists(slice_names, min_size=2, max_size=6, unique=True))
    def test_a_cycle_names_every_slice_in_it(self, *, names: list[str]) -> None:
        successors = islice(cycle(names), 1, None)
        ring = create_plan([
            msgspec.structs.replace(create_slice(name, [f'src/{name}.py']), after=(nxt,))
            for name, nxt in zip(names, successors, strict=False)
        ])
        waves = SliceGraph(plan=ring).schedule_waves()
        assert isinstance(waves, DependencyCycleError)
        assert set(waves.slice_names) == set(names)


class TestAncestors:
    @given(plan=ordered_plans())
    def test_direct_dependencies_are_ancestors(self, *, plan: PlannedWork) -> None:
        slice_graph = SliceGraph(plan=plan)
        missing = {
            (work_slice.name, dependency)
            for work_slice in plan.slices
            for dependency in work_slice.after
            if dependency not in slice_graph.find_ancestors(work_slice.name)
        }
        assert not missing

    @given(plan=ordered_plans(), data=st.data())
    def test_ordering_is_symmetric(self, *, plan: PlannedWork, data: st.DataObject) -> None:
        names = sorted(plan.slice_names)
        first = data.draw(st.sampled_from(names))
        second = data.draw(st.sampled_from(names))
        slice_graph = SliceGraph(plan=plan)
        forward = slice_graph.is_ordered(first, second)
        assert forward == slice_graph.is_ordered(second, first)
