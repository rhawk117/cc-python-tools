"""Test support for work plans: strategies for valid plans and a builder for one slice.

Imported by the plan tests.
"""

from typing import TYPE_CHECKING

import msgspec
from hypothesis import strategies as st

from worker_orchestration.schemas.plans import PlannedWork, WorkSlice

if TYPE_CHECKING:
    from collections.abc import Sequence

slice_names = st.from_regex(r'[a-z][a-z0-9-]{0,12}', fullmatch=True)
source_paths = st.from_regex(r'src/pkg/[a-z]{1,8}\.py', fullmatch=True)
outside_paths = st.from_regex(r'docs/[a-z]{1,8}\.md', fullmatch=True)


def create_slice(name: str, files: Sequence[str]) -> WorkSlice:
    return WorkSlice(
        name=name,
        agent='pip-squeak',
        files=tuple(files),
        behavior=f'{name} does its part.',
        done_when=f'the tests for {name} pass',
    )


def create_plan(slices: Sequence[WorkSlice]) -> PlannedWork:
    return PlannedWork(goal='Exercise the plan tools.', slices=tuple(slices))


@st.composite
def ordered_plans(draw: st.DrawFn) -> PlannedWork:
    names = draw(st.lists(slice_names, min_size=1, max_size=8, unique=True))
    slices: list[WorkSlice] = []
    for name in names:
        earlier_names = [work_slice.name for work_slice in slices]
        after = draw(st.sets(st.sampled_from(earlier_names))) if earlier_names else set()
        work_slice = create_slice(name, [f'src/pkg/{name}.py'])
        slices.append(msgspec.structs.replace(work_slice, after=tuple(sorted(after))))
    return create_plan(slices)
