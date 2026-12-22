"""Turns picked findings into a work plan with one slice per file.

Source files go to python-worker. Test files go to property-test-writer with the module
their imports point at, when exactly one tracked non-test module matches; otherwise the
module is left empty for the orchestrator to fill, and the plan check names the slice;
a test file that does not parse has no module to infer.
A root conftest.py and the suite-layout rules have no module under test, so they go to
python-worker. A test slice runs after the slice that fixes its module.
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

from test_harness.idioms.source import ImportMap

from worker_orchestration.findings.verification import is_checker_finding
from worker_orchestration.plans.domain import WorkPlan, WorkSlice

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from worker_orchestration.findings.domain import Finding, FindingsRecord
    from worker_orchestration.plans.domain import AgentName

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


@dataclass(slots=True, kw_only=True, frozen=True)
class ModuleLocator:
    tracked_paths: frozenset[str]
    test_paths: frozenset[str]

    def matches_candidate(self, tracked_path: str, candidate: str) -> bool:
        return tracked_path == candidate or tracked_path.endswith(f'/{candidate}')

    def find_tracked_modules(self, candidate: str) -> set[str]:
        return {
            tracked_path
            for tracked_path in self.tracked_paths.difference(self.test_paths)
            if self.matches_candidate(tracked_path, candidate)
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
class FixPlanner:
    record: FindingsRecord
    module_locator: ModuleLocator
    test_sources: dict[str, str]

    def route_agent(self, path: str, findings: Sequence[Finding]) -> AgentName:
        if path not in self.record.test_paths:
            return 'python-worker'

        layout_rules = SUITE_LAYOUT_RULES.intersection(map(attrgetter('rule'), findings))
        if PurePosixPath(path).name == 'conftest.py' or layout_rules:
            return 'python-worker'

        return 'property-test-writer'

    def create_source_slice(self, path: str, findings: Sequence[Finding]) -> WorkSlice:
        return WorkSlice(
            name=name_fix_slice(path),
            agent='python-worker',
            files=(path,),
            behavior=SOURCE_BEHAVIOR,
            done_when=SOURCE_DONE_CRITERIA.describe(findings),
            findings=tuple(map(describe_fix, findings)),
        )

    def create_test_slice(
        self, path: str, findings: Sequence[Finding], fixed_paths: frozenset[str]
    ) -> WorkSlice:
        module = self.module_locator.locate_module(self.test_sources.get(path, ''))
        is_fixed = module is not None and module in fixed_paths
        after = (name_fix_slice(module),) if is_fixed else ()
        return WorkSlice(
            name=name_fix_slice(path),
            agent='property-test-writer',
            files=(path,),
            behavior=TEST_BEHAVIOR,
            done_when=TEST_DONE_CRITERIA.describe(findings),
            module=module,
            tests=(path,),
            findings=tuple(map(describe_fix, findings)),
            after=after,
        )

    def create_fix_slice(
        self, path: str, findings: Sequence[Finding], fixed_paths: frozenset[str]
    ) -> WorkSlice:
        if self.route_agent(path, findings) == 'python-worker':
            return self.create_source_slice(path, findings)

        return self.create_test_slice(path, findings, fixed_paths)

    def create_fix_plan(self, picked: Iterable[Finding]) -> WorkPlan:
        ordered_findings = sorted(picked, key=attrgetter('path', 'line'))
        file_groups = [
            (path, list(group)) for path, group in groupby(ordered_findings, key=attrgetter('path'))
        ]
        fixed_paths = frozenset(path for path, _ in file_groups)
        slices = tuple(
            self.create_fix_slice(path, findings, fixed_paths) for path, findings in file_groups
        )
        return WorkPlan(goal='Fix the picked convention findings.', slices=slices)
