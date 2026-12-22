"""The order slices run in: each slice's ancestors, and the waves that can run at once.

A wave holds every slice whose dependencies all sit in earlier waves, so slices in one
wave may run in parallel. Dependencies on unknown slices are ignored here; the plan
policy reports them.
"""

from contextlib import suppress
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING

from worker_orchestration.errors import OrchestrationError
from worker_orchestration.plans.domain import WorkSlice

if TYPE_CHECKING:
    from collections.abc import Iterable

    from worker_orchestration.plans.domain import WorkPlan


class DependencyCycleError(OrchestrationError):
    def __init__(self, *, slice_names: Iterable[str]) -> None:
        self.slice_names = tuple(sorted(slice_names))
        listed = ', '.join(self.slice_names)
        super().__init__(f'these slices wait on each other in a cycle: {listed}')


type Waves = list[list[WorkSlice]]


@dataclass(slots=True, kw_only=True, frozen=True)
class SliceGraph:
    plan: WorkPlan

    @property
    def dependencies(self) -> dict[str, frozenset[str]]:
        known_names = self.plan.slice_names
        return {
            work_slice.name: known_names.intersection(work_slice.after)
            for work_slice in self.plan.slices
        }

    def find_ancestors(self, slice_name: str) -> frozenset[str]:
        dependencies = self.dependencies
        ancestors: set[str] = set()
        frontier = set(dependencies.get(slice_name, ()))
        while frontier:
            ancestors.update(frontier)
            parents = chain.from_iterable(dependencies[name] for name in frontier)
            frontier = set(parents).difference(ancestors)
        return frozenset(ancestors)

    def is_ordered(self, first_name: str, second_name: str) -> bool:
        runs_first = first_name in self.find_ancestors(second_name)
        return runs_first or second_name in self.find_ancestors(first_name)

    def schedule_waves(self) -> Waves | DependencyCycleError:
        slices_by_name = {work_slice.name: work_slice for work_slice in self.plan.slices}
        sorter = TopologicalSorter(self.dependencies)
        with suppress(CycleError):
            sorter.prepare()

        waves: Waves = []
        while ready_names := sorter.get_ready():
            waves.append([slices_by_name[name] for name in sorted(ready_names)])
            sorter.done(*ready_names)

        scheduled_names = map(attrgetter('name'), chain.from_iterable(waves))
        if waiting := set(slices_by_name).difference(scheduled_names):
            return DependencyCycleError(slice_names=waiting)

        return waves
