"""Which files changed since the plan started, measured against the files it planned.

A change to a planned file is expected. A change to any other file is unexpected: a
worker strayed, or created a file its brief did not name. Files that were already dirty
when the baseline was taken count only if their content changed again.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from worker_orchestration.schemas.base import FrozenStruct

if TYPE_CHECKING:
    from collections.abc import Iterable

    from worker_orchestration.schemas.plans import PlannedWork, WorkSlice


class ScopeReport(FrozenStruct, frozen=True):
    slice_name: str | None
    in_scope: Sequence[str]
    other_slices: Sequence[str]
    unexpected: Sequence[str]

    @property
    def strayed(self) -> bool:
        return bool(self.unexpected)


def sort_paths(paths: Iterable[str]) -> tuple[str, ...]:
    return tuple(sorted(paths))


def measure_scope(
    plan: PlannedWork, changed_paths: set[str], work_slice: WorkSlice | None = None
) -> ScopeReport:
    allowed_paths = frozenset(work_slice.files) if work_slice else plan.planned_files
    slice_name = work_slice.name if work_slice else None
    planned_changes = changed_paths.intersection(plan.planned_files)
    return ScopeReport(
        slice_name=slice_name,
        in_scope=sort_paths(changed_paths.intersection(allowed_paths)),
        other_slices=sort_paths(planned_changes.difference(allowed_paths)),
        unexpected=sort_paths(changed_paths.difference(plan.planned_files)),
    )
