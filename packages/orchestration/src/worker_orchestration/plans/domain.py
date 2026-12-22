"""A work plan: the slices an orchestrator hands to worker agents, and their order.

Agents write and edit plans, so the format is YAML and unknown keys are rejected. A
slice names every file it may change; `after` names the slices that must finish first.
Both test agents, property-test-writer and test-rewriter, edit tests only; the
property-test-writer always works against a named module.
"""

from itertools import chain
from typing import Annotated, Literal

import msgspec

from worker_orchestration.structs import FrozenStruct

UNFINISHED_MARKER = 'FILL IN'
type AgentName = Literal['python-worker', 'property-test-writer', 'test-rewriter']
SliceName = Annotated[str, msgspec.Meta(pattern=r'^[a-z0-9][a-z0-9-]*$')]
SlicePaths = Annotated[tuple[str, ...], msgspec.Meta(min_length=1)]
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
    tests: tuple[str, ...] = ()
    reuse: tuple[str, ...] = ()
    findings: tuple[str, ...] = ()
    after: tuple[str, ...] = ()

    @property
    def writes_tests(self) -> bool:
        return self.agent != 'python-worker'


class WorkPlan(FrozenStruct, frozen=True):
    goal: PlanText
    slices: tuple[WorkSlice, ...]
    conventions: ConventionChoice | None = None
    check_commands: tuple[PlanText, ...] = ()
    stages: tuple[AgreedStage, ...] = ()
    contract_file: PlanText | None = None

    @property
    def slice_names(self) -> frozenset[str]:
        return frozenset(work_slice.name for work_slice in self.slices)

    @property
    def planned_files(self) -> frozenset[str]:
        return frozenset(chain.from_iterable(work_slice.files for work_slice in self.slices))

    def find_slice(self, name: str) -> WorkSlice | None:
        return next((item for item in self.slices if item.name == name), None)
