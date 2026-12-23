"""The order slices run in: each slice's ancestors, and the waves that can run at once.

Named slices keep the order they were given in, except that each follows the named
slices it waits on.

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

from worker_orchestration.core.exception import DependencyCycleError
from worker_orchestration.schemas.plans import WorkSlice

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.schemas.plans import PlannedWork


type Waves = list[list[WorkSlice]]


@dataclass(slots=True, kw_only=True, frozen=True)
class SliceGraph:
    plan: PlannedWork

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

    def order_slices(
        self, work_slices: Sequence[WorkSlice]
    ) -> list[WorkSlice] | DependencyCycleError:
        if isinstance(waves := self.schedule_waves(), DependencyCycleError):
            return waves

        pending = {work_slice.name: work_slice for work_slice in work_slices}
        ordered: list[WorkSlice] = []
        while pending:
            ready_name = next(
                name for name in pending if self.find_ancestors(name).isdisjoint(pending)
            )
            ordered.append(pending.pop(ready_name))
        return ordered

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
