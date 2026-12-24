"""What one upgrade run has settled so far, kept on disk so the run survives a lost context.

Preflight writes the state: the suite's weight before the run and the regression tests it
must keep. Later commands add the readers and which of them have answered, the plan, its
approval and the final comparison. A locked test holds a digest of its code, so an edited
one is noticed as well as a deleted one.

Mutation results are kept per source module. A module is complete when every fault that can
be planted in it was tried; a sample shows what the suite loses, but not that a test is
worthless. A module whose tests could not run holds the problem instead of results.
"""

from collections.abc import Mapping, Sequence
from typing import Literal

import msgspec
from test_harness.services.value.report import CampaignSummary

from worker_orchestration.schemas.base import FrozenStruct

type FileKind = Literal['tests', 'source']


class SuiteWeight(FrozenStruct, frozen=True):
    lines: int
    seconds: float


class LockedTest(FrozenStruct, frozen=True):
    path: str
    name: str
    reason: str
    digest: str


class ReaderBatch(FrozenStruct, frozen=True):
    number: int
    kind: FileKind
    paths: Sequence[str]


class UpgradeState(FrozenStruct, frozen=True):
    before: SuiteWeight
    locked: Sequence[LockedTest] = ()
    readers: Sequence[ReaderBatch] | None = None
    answered: frozenset[int] = frozenset()
    planned: bool = False
    approved: bool = False
    allowed_lines: int = 0
    compared: bool = False

    @property
    def reader_numbers(self) -> frozenset[int]:
        return frozenset(batch.number for batch in self.readers or ())

    @property
    def waiting_readers(self) -> list[ReaderBatch]:
        return [batch for batch in self.readers or () if batch.number not in self.answered]

    def record_readers(self, readers: Sequence[ReaderBatch]) -> UpgradeState:
        return msgspec.structs.replace(self, readers=tuple(readers), answered=frozenset())

    def record_answers(self, numbers: frozenset[int]) -> UpgradeState:
        return msgspec.structs.replace(self, answered=self.answered.union(numbers))

    def record_plan(self) -> UpgradeState:
        return msgspec.structs.replace(self, planned=True, approved=False, compared=False)

    def record_approval(self, allowed_lines: int) -> UpgradeState:
        return msgspec.structs.replace(self, approved=True, allowed_lines=allowed_lines)

    def record_comparison(self, *, clean: bool) -> UpgradeState:
        return msgspec.structs.replace(self, compared=clean)


class ModuleMeasure(FrozenStruct, frozen=True):
    tests: Sequence[str]
    max_mutants: int
    summary: CampaignSummary
    complete: bool = True
    problem: str = ''

    @property
    def caught(self) -> frozenset[str]:
        return frozenset(outcome.label for outcome in self.summary.outcomes).difference(
            self.summary.survivors
        )


class MeasuredSuite(FrozenStruct, frozen=True):
    modules: Mapping[str, ModuleMeasure] = msgspec.field(default_factory=dict)

    @property
    def complete_modules(self) -> frozenset[str]:
        return frozenset(
            module
            for module, measure in self.modules.items()
            if measure.complete and not measure.problem
        )

    def add_module(self, module: str, measure: ModuleMeasure) -> MeasuredSuite:
        return MeasuredSuite(modules={**self.modules, module: measure})

    def needs_measure(self, module: str, max_mutants: int) -> bool:
        measure = self.modules.get(module)
        if measure is None or measure.problem:
            return True

        return not measure.complete and measure.max_mutants < max_mutants
