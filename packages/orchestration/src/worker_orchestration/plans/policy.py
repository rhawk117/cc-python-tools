"""Everything that makes a work plan unsafe to dispatch, returned as values.

Two slices that share a file must be ordered, or two workers would edit it at once. A
slice still holding the FILL IN marker is not written yet. A hypothetically
test slice must name its module, and every test slice runs after every slice that changes
its module, or it measures code that is about to change. Paths are repository-relative
POSIX paths as git reports them, or scope checks and file comparisons miss them.

A plan without conventions, check commands or stages gets a warning, not a problem, so
plan files written without those keys keep passing.
"""

from collections import Counter
from dataclasses import dataclass
from itertools import chain, combinations
from operator import attrgetter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from worker_orchestration.errors import OrchestrationError
from worker_orchestration.plans.domain import UNFINISHED_MARKER
from worker_orchestration.plans.graph import SliceGraph

if TYPE_CHECKING:
    from worker_orchestration.plans.domain import AgentName, WorkPlan, WorkSlice


class DuplicateSliceNameError(OrchestrationError):
    def __init__(self, *, slice_name: str) -> None:
        self.slice_name = slice_name
        super().__init__(f'more than one slice is named {slice_name}')


class UnknownDependencyError(OrchestrationError):
    def __init__(self, *, slice_name: str, dependency: str) -> None:
        self.slice_name = slice_name
        self.dependency = dependency
        super().__init__(f'{slice_name} runs after {dependency}, which no slice is named')


class MissingModuleError(OrchestrationError):
    def __init__(self, *, slice_name: str, agent: AgentName) -> None:
        self.slice_name = slice_name
        self.agent = agent
        super().__init__(f'{slice_name} goes to {agent} but names no module to test')


class UnfinishedSliceError(OrchestrationError):
    def __init__(self, *, slice_name: str, field_name: str) -> None:
        self.slice_name = slice_name
        self.field_name = field_name
        super().__init__(
            f'{slice_name} still has {UNFINISHED_MARKER} in {field_name}; '
            'write it before dispatching'
        )


def describe_unfinished_fields(work_slice: WorkSlice) -> list[UnfinishedSliceError]:
    written_fields = {'behavior': work_slice.behavior, 'done_when': work_slice.done_when}
    return [
        UnfinishedSliceError(slice_name=work_slice.name, field_name=field_name)
        for field_name, text in written_fields.items()
        if UNFINISHED_MARKER in text
    ]


def describe_missing_module(work_slice: WorkSlice) -> list[MissingModuleError]:
    if work_slice.agent != 'hypothetically' or work_slice.module not in {None, ''}:
        return []

    return [MissingModuleError(slice_name=work_slice.name, agent=work_slice.agent)]


class FileContentionError(OrchestrationError):
    def __init__(self, *, path: str, first_slice: str, second_slice: str) -> None:
        self.path = path
        self.first_slice = first_slice
        self.second_slice = second_slice
        super().__init__(
            f'{first_slice} and {second_slice} both change {path} and neither runs after the other'
        )


class UnorderedTestSliceError(OrchestrationError):
    def __init__(self, *, test_slice: str, source_slice: str, module: str) -> None:
        self.test_slice = test_slice
        self.source_slice = source_slice
        self.module = module
        super().__init__(
            f'{test_slice} tests {module}, which {source_slice} changes; '
            f'make {test_slice} run after {source_slice}'
        )


def describe_contention(
    slice_graph: SliceGraph, first_slice: WorkSlice, second_slice: WorkSlice
) -> list[FileContentionError]:
    if slice_graph.is_ordered(first_slice.name, second_slice.name):
        return []

    shared_paths = sorted(set(first_slice.files).intersection(second_slice.files))
    return [
        FileContentionError(path=path, first_slice=first_slice.name, second_slice=second_slice.name)
        for path in shared_paths
    ]


class UnsafeSlicePathError(OrchestrationError):
    def __init__(self, *, slice_name: str, path: str) -> None:
        self.slice_name = slice_name
        self.path = path
        super().__init__(
            f'{slice_name} names {path}; write paths relative to the repository root, '
            'with no ./, .. or leading /'
        )


type PlanIssue = (
    DuplicateSliceNameError
    | UnknownDependencyError
    | MissingModuleError
    | UnfinishedSliceError
    | FileContentionError
    | UnorderedTestSliceError
    | UnsafeSlicePathError
)


def is_repository_path(path: str) -> bool:
    repository_path = PurePosixPath(path)
    if repository_path.is_absolute() or '..' in repository_path.parts:
        return False

    return repository_path.as_posix() == path


def describe_unordered_tests(
    slice_graph: SliceGraph, test_slice: WorkSlice
) -> list[UnorderedTestSliceError]:
    ancestors = slice_graph.find_ancestors(test_slice.name)
    module = test_slice.module or ''
    return [
        UnorderedTestSliceError(
            test_slice=test_slice.name, source_slice=source_slice.name, module=module
        )
        for source_slice in slice_graph.plan.slices
        if module in source_slice.files
        and source_slice.name not in ancestors
        and source_slice.name != test_slice.name
    ]


@dataclass(slots=True, kw_only=True, frozen=True)
class PlanPolicy:
    plan: WorkPlan

    @property
    def slice_graph(self) -> SliceGraph:
        return SliceGraph(plan=self.plan)

    def find_duplicate_name_issues(self) -> list[DuplicateSliceNameError]:
        name_counts = Counter(work_slice.name for work_slice in self.plan.slices)
        return [
            DuplicateSliceNameError(slice_name=name)
            for name, count in sorted(name_counts.items())
            if count > 1
        ]

    def find_unknown_dependency_issues(self) -> list[UnknownDependencyError]:
        known_names = self.plan.slice_names
        return [
            UnknownDependencyError(slice_name=work_slice.name, dependency=dependency)
            for work_slice in self.plan.slices
            for dependency in work_slice.after
            if dependency not in known_names
        ]

    def find_incomplete_slice_issues(self) -> list[PlanIssue]:
        return list(
            chain.from_iterable(
                chain(describe_missing_module(item), describe_unfinished_fields(item))
                for item in self.plan.slices
            )
        )

    def find_file_contention_issues(self) -> list[FileContentionError]:
        slice_graph = self.slice_graph
        slice_pairs = combinations(self.plan.slices, 2)
        return list(
            chain.from_iterable(
                describe_contention(slice_graph, first_slice, second_slice)
                for first_slice, second_slice in slice_pairs
            )
        )

    def find_unordered_test_issues(self) -> list[UnorderedTestSliceError]:
        slice_graph = self.slice_graph
        test_slices = filter(attrgetter('writes_tests'), self.plan.slices)
        return list(
            chain.from_iterable(
                describe_unordered_tests(slice_graph, test_slice) for test_slice in test_slices
            )
        )

    def find_unsafe_path_issues(self) -> list[UnsafeSlicePathError]:
        return [
            UnsafeSlicePathError(slice_name=work_slice.name, path=path)
            for work_slice in self.plan.slices
            for path in chain(work_slice.files, filter(None, [work_slice.module]))
            if not is_repository_path(path)
        ]

    def get_plan_warnings(self) -> list[str]:
        recorded_values = {
            'conventions': ('conventions', self.plan.conventions),
            'check_commands': ('check commands', self.plan.check_commands),
            'stages': ('stages', self.plan.stages),
        }
        return [
            f'the plan records no {label}; the build stage needs the {key} key'
            for key, (label, value) in recorded_values.items()
            if not value
        ]

    def get_plan_issues(self) -> list[PlanIssue]:
        return list(
            chain(
                self.find_duplicate_name_issues(),
                self.find_unknown_dependency_issues(),
                self.find_incomplete_slice_issues(),
                self.find_file_contention_issues(),
                self.find_unordered_test_issues(),
                self.find_unsafe_path_issues(),
            )
        )
