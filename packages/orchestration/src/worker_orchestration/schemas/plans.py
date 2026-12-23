"""A work plan: the slices an orchestrator hands to worker agents, and their order.

Agents write and edit plans, so the format is YAML and unknown keys are rejected. A
slice names every file it may change; `after` names the slices that must finish first.
The hypothetically agent edits tests only and always works against a named module.
"""

from collections.abc import Sequence
from itertools import chain
from typing import Annotated, Literal

import msgspec

from worker_orchestration.schemas.base import FrozenStruct

UNFINISHED_MARKER = 'FILL IN'
type AgentName = Literal['pip-squeak', 'hypothetically']
SliceName = Annotated[str, msgspec.Meta(pattern=r'^[a-z0-9][a-z0-9-]*$')]
SlicePaths = Annotated[Sequence[str], msgspec.Meta(min_length=1)]
PlanText = Annotated[str, msgspec.Meta(min_length=1)]
type ConventionChoice = Literal['project', 'plugin', 'plugin-where-silent']
type AgreedStage = Literal['contract', 'build', 'tests', 'review']


class WorkSlice(FrozenStruct, frozen=True):
    name: SliceName
    agent: AgentName
    files: SlicePaths
    behavior: PlanText
    done_when: PlanText
    module: str | None = None
    tests: Sequence[str] = ()
    reuse: Sequence[str] = ()
    findings: Sequence[str] = ()
    after: Sequence[str] = ()

    @property
    def writes_tests(self) -> bool:
        return self.agent != 'pip-squeak'


class PlannedWork(FrozenStruct, frozen=True):
    goal: PlanText
    slices: Sequence[WorkSlice]
    conventions: ConventionChoice | None = None
    check_commands: Sequence[PlanText] = ()
    repository_tests: Sequence[PlanText] = ()
    setup_commands: Sequence[PlanText] = ()
    behavior_commands: Sequence[PlanText] = ()
    stages: Sequence[AgreedStage] = ()
    contract_file: PlanText | None = None

    @property
    def slice_names(self) -> frozenset[str]:
        return frozenset(work_slice.name for work_slice in self.slices)

    @property
    def planned_files(self) -> frozenset[str]:
        return frozenset(chain.from_iterable(work_slice.files for work_slice in self.slices))

    def find_slice(self, name: str) -> WorkSlice | None:
        return next((item for item in self.slices if item.name == name), None)
