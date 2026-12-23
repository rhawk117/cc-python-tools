"""Turns picked findings into a work plan of slices that group related files.

Source files go to pip-squeak. Test modules go to hypothetically with the module
their imports point at, when exactly one tracked non-test module matches; otherwise the
module is left empty for the orchestrator to fill, and the plan check names the slice.
Test-support files, conftest.py among them, and the suite-layout rules have no module
under test, so they go to pip-squeak. A test slice runs after the slice that holds its
module.
"""

from dataclasses import dataclass, field
from itertools import groupby
from operator import attrgetter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from worker_orchestration.schemas.plans import PlannedWork, WorkSlice
from worker_orchestration.services.findings.grouping import RoutedFile, SliceFiller, SliceLimits
from worker_orchestration.services.findings.slice_wording import (
    SOURCE_BEHAVIOR,
    SOURCE_DONE_CRITERIA,
    TEST_BEHAVIOR,
    TEST_DONE_CRITERIA,
    describe_behavior,
    describe_fix,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from worker_orchestration.schemas.findings import Finding, FindingsRecord
    from worker_orchestration.services.findings.grouping import NamedSlice
    from worker_orchestration.services.findings.module_location import ModuleLocator

SUITE_LAYOUT_RULES = frozenset({
    'required-profiles',
    'assert-rewrite',
    'ci-profile-parent',
    'tier-directory',
})


def has_no_module_under_test(path: str, findings: Sequence[Finding]) -> bool:
    file_path = PurePosixPath(path)
    is_test_module = file_path.match('test_*.py') or file_path.match('*_test.py')
    layout_rules = SUITE_LAYOUT_RULES.intersection(map(attrgetter('rule'), findings))
    return not is_test_module or bool(layout_rules)


@dataclass(slots=True, kw_only=True, frozen=True)
class FixPlanner:
    record: FindingsRecord
    module_locator: ModuleLocator
    test_sources: dict[str, str]
    limits: SliceLimits = field(default_factory=SliceLimits)

    def route_file(self, path: str, findings: Sequence[Finding]) -> RoutedFile:
        if path not in self.record.test_paths:
            return RoutedFile(path=path, findings=findings, agent='pip-squeak', is_test=False)

        if has_no_module_under_test(path, findings):
            return RoutedFile(path=path, findings=findings, agent='pip-squeak', is_test=True)

        return RoutedFile(
            path=path,
            findings=findings,
            agent='hypothetically',
            is_test=True,
            module=self.module_locator.locate_module(self.test_sources.get(path, '')),
        )

    def create_work_slice(
        self, named_slice: NamedSlice, slice_names_by_path: dict[str, str]
    ) -> WorkSlice:
        file_slice = named_slice.file_slice
        paths = file_slice.paths
        findings = file_slice.findings
        described_fixes = tuple(map(describe_fix, findings))
        if file_slice.agent == 'pip-squeak':
            return WorkSlice(
                name=named_slice.name,
                agent=file_slice.agent,
                files=paths,
                behavior=describe_behavior(SOURCE_BEHAVIOR, findings),
                done_when=SOURCE_DONE_CRITERIA.describe(findings, file_count=len(paths)),
                findings=described_fixes,
            )

        module = file_slice.module
        module_slice_name = slice_names_by_path.get(module) if module else None
        return WorkSlice(
            name=named_slice.name,
            agent=file_slice.agent,
            files=paths,
            behavior=describe_behavior(TEST_BEHAVIOR, findings),
            done_when=TEST_DONE_CRITERIA.describe(findings, file_count=len(paths)),
            module=module,
            tests=paths,
            findings=described_fixes,
            after=(module_slice_name,) if module_slice_name else (),
        )

    def create_fix_plan(self, picked: Iterable[Finding]) -> PlannedWork:
        ordered_findings = sorted(picked, key=attrgetter('path', 'line'))
        routed_files = [
            self.route_file(path, tuple(group))
            for path, group in groupby(ordered_findings, key=attrgetter('path'))
        ]
        slice_filler = SliceFiller(limits=self.limits)
        named_slices = slice_filler.group_files(routed_files)
        slice_names_by_path = {
            path: named_slice.name
            for named_slice in named_slices
            for path in named_slice.file_slice.paths
        }
        slices = tuple(
            self.create_work_slice(named_slice, slice_names_by_path) for named_slice in named_slices
        )
        return PlannedWork(goal='Fix the picked convention findings.', slices=slices)
