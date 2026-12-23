"""Turns picked findings into a work plan with one slice per file.

Source files go to pip-squeak. Test files go to hypothetically with the module
their imports point at, when exactly one tracked non-test module matches; otherwise the
module is left empty for the orchestrator to fill, and the plan check names the slice;
a test file that does not parse has no module to infer.
A root conftest.py and the suite-layout rules have no module under test, so they go to
pip-squeak. A test slice runs after the slice that fixes its module.
A slice is done when the checkers rerun clean, when a new read confirms the change, or
both, following the sources of its findings.
"""

import ast
import re
from dataclasses import dataclass
from itertools import chain, groupby
from operator import attrgetter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from test_harness.services.idioms.source import ImportMap

from worker_orchestration.schemas.plans import PlannedWork, WorkSlice
from worker_orchestration.services.findings.verification import is_checker_finding

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from worker_orchestration.schemas.findings import Finding, FindingsRecord
    from worker_orchestration.schemas.plans import AgentName

SUITE_LAYOUT_RULES = frozenset({
    'required-profiles',
    'assert-rewrite',
    'ci-profile-parent',
    'tier-directory',
})
SOURCE_BEHAVIOR = 'Fix the findings listed here without changing what the code does.'
TEST_BEHAVIOR = (
    'Rewrite the tests so the findings listed here are gone and every claim the old '
    'tests made still holds.'
)


@dataclass(slots=True, kw_only=True, frozen=True)
class DoneCriteria:
    checked: str
    reread: str
    mixed: str

    def describe(self, findings: Sequence[Finding]) -> str:
        checker_flags = set(map(is_checker_finding, findings))
        if checker_flags == {True}:
            return self.checked

        if checker_flags == {False}:
            return self.reread

        return self.mixed


SOURCE_DONE_CRITERIA = DoneCriteria(
    checked=(
        'The findings listed here no longer appear when the checkers rerun on this file, '
        'and the tests that cover it pass.'
    ),
    reread=(
        'A new read of this file confirms the change for each finding listed here, '
        'and the tests that cover it pass.'
    ),
    mixed=(
        'The checker findings listed here no longer appear when the checkers rerun on this '
        'file, a new read confirms the change for the instruction and review findings, '
        'and the tests that cover it pass.'
    ),
)
TEST_DONE_CRITERIA = DoneCriteria(
    checked=(
        'The findings listed here no longer appear in test-harness check, and the tests pass.'
    ),
    reread=(
        'A new read of this file confirms the change for each finding listed here, '
        'and the tests pass.'
    ),
    mixed=(
        'The checker findings listed here no longer appear in test-harness check, '
        'a new read confirms the change for the instruction and review findings, '
        'and the tests pass.'
    ),
)


def name_fix_slice(path: str) -> str:
    return 'fix-' + re.sub(r'[^a-z0-9]+', '-', path.lower()).strip('-')


def describe_fix(finding: Finding) -> str:
    target = finding.matched or finding.message
    replacement = f' -> {finding.write}' if finding.write else ''
    reference = f' ({finding.docs})' if finding.docs else ''
    return f'L{finding.line} {finding.rule}: {target}{replacement}{reference}'


def iter_module_candidates(qualified_name: str) -> Iterator[str]:
    module_path = qualified_name.replace('.', '/')
    yield from (f'{module_path}.py', f'{module_path}/__init__.py')
    parent_path, _, _ = module_path.rpartition('/')
    if parent_path:
        yield from (f'{parent_path}.py', f'{parent_path}/__init__.py')


def matches_candidate(tracked_path: str, candidate: str) -> bool:
    return tracked_path == candidate or tracked_path.endswith(f'/{candidate}')


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleLocator:
    tracked_paths: frozenset[str]
    test_paths: frozenset[str]

    def find_tracked_modules(self, candidate: str) -> set[str]:
        return {
            tracked_path
            for tracked_path in self.tracked_paths.difference(self.test_paths)
            if matches_candidate(tracked_path, candidate)
        }

    def locate_module(self, test_source: str) -> str | None:
        try:
            test_tree = ast.parse(test_source)
        except SyntaxError:
            return None

        import_map = ImportMap.read(test_tree)
        candidates = chain.from_iterable(map(iter_module_candidates, import_map.aliases.values()))
        modules = set(chain.from_iterable(map(self.find_tracked_modules, candidates)))
        if len(modules) != 1:
            return None

        [module] = modules
        return module


@dataclass(slots=True, kw_only=True, frozen=True)
class FileFindings:
    path: str
    findings: tuple[Finding, ...]

    @property
    def slice_name(self) -> str:
        return name_fix_slice(self.path)

    @property
    def described_fixes(self) -> tuple[str, ...]:
        return tuple(map(describe_fix, self.findings))

    @property
    def has_no_module_under_test(self) -> bool:
        layout_rules = SUITE_LAYOUT_RULES.intersection(map(attrgetter('rule'), self.findings))
        return PurePosixPath(self.path).name == 'conftest.py' or bool(layout_rules)

    def create_source_slice(self) -> WorkSlice:
        return WorkSlice(
            name=self.slice_name,
            agent='pip-squeak',
            files=(self.path,),
            behavior=SOURCE_BEHAVIOR,
            done_when=SOURCE_DONE_CRITERIA.describe(self.findings),
            findings=self.described_fixes,
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class FixPlanner:
    record: FindingsRecord
    module_locator: ModuleLocator
    test_sources: dict[str, str]

    def route_agent(self, file_findings: FileFindings) -> AgentName:
        if file_findings.path not in self.record.test_paths:
            return 'pip-squeak'

        if file_findings.has_no_module_under_test:
            return 'pip-squeak'

        return 'hypothetically'

    def create_test_slice(
        self, file_findings: FileFindings, fixed_paths: frozenset[str]
    ) -> WorkSlice:
        path = file_findings.path
        module = self.module_locator.locate_module(self.test_sources.get(path, ''))
        is_fixed = module is not None and module in fixed_paths
        after = (name_fix_slice(module),) if is_fixed else ()
        return WorkSlice(
            name=file_findings.slice_name,
            agent='hypothetically',
            files=(path,),
            behavior=TEST_BEHAVIOR,
            done_when=TEST_DONE_CRITERIA.describe(file_findings.findings),
            module=module,
            tests=(path,),
            findings=file_findings.described_fixes,
            after=after,
        )

    def create_fix_slice(
        self, file_findings: FileFindings, fixed_paths: frozenset[str]
    ) -> WorkSlice:
        if self.route_agent(file_findings) == 'pip-squeak':
            return file_findings.create_source_slice()

        return self.create_test_slice(file_findings, fixed_paths)

    def create_fix_plan(self, picked: Iterable[Finding]) -> PlannedWork:
        ordered_findings = sorted(picked, key=attrgetter('path', 'line'))
        files_findings = [
            FileFindings(path=path, findings=tuple(group))
            for path, group in groupby(ordered_findings, key=attrgetter('path'))
        ]
        fixed_paths = frozenset(map(attrgetter('path'), files_findings))
        slices = tuple(
            self.create_fix_slice(file_findings, fixed_paths) for file_findings in files_findings
        )
        return PlannedWork(goal='Fix the picked convention findings.', slices=slices)
