"""Turns picked findings into a work plan of slices that group related files.

Source files go to pip-squeak. Test modules go to hypothetically with the module
their imports point at, when exactly one tracked non-test module matches; otherwise the
module is left empty for the orchestrator to fill, and the plan check names the slice;
a test file that does not parse has no module to infer.
Test-support files, conftest.py among them, and the suite-layout rules have no module
under test, so they go to pip-squeak. A test slice runs after the slice that holds its
module.
A slice is done when the checkers rerun clean, when a new read confirms the change, or
both, following the sources of its findings.
"""

import ast
from collections import Counter
from dataclasses import asdict, dataclass, field
from itertools import chain, groupby
from operator import attrgetter
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from test_harness.services.idioms.source import ImportMap

from worker_orchestration.schemas.plans import PlannedWork, WorkSlice
from worker_orchestration.services.findings.grouping import RoutedFile, SliceFiller
from worker_orchestration.services.findings.verification import is_checker_finding

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from worker_orchestration.schemas.findings import Finding, FindingsRecord
    from worker_orchestration.services.findings.grouping import NamedSlice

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
class DoneWording:
    files: str
    them: str
    checkers: str


@dataclass(slots=True, kw_only=True, frozen=True)
class DoneCriteria:
    checked: str
    reread: str
    mixed: str

    def select_template(self, findings: Sequence[Finding]) -> str:
        checker_flags = set(map(is_checker_finding, findings))
        if checker_flags == {True}:
            return self.checked

        if checker_flags == {False}:
            return self.reread

        return self.mixed

    def describe(self, findings: Sequence[Finding], *, file_count: int) -> str:
        sources = set(map(attrgetter('source'), findings))
        has_idiom_findings = 'python-idioms' in sources
        wording = DoneWording(
            files='these files' if file_count > 1 else 'this file',
            them='them' if file_count > 1 else 'it',
            checkers=(
                'test-harness check and idiom-check' if has_idiom_findings else 'test-harness check'
            ),
        )
        return self.select_template(findings).format_map(asdict(wording))


SOURCE_DONE_CRITERIA = DoneCriteria(
    checked=(
        'The findings listed here no longer appear when the checkers rerun on {files}, '
        'and the tests that cover {them} pass.'
    ),
    reread=(
        'A new read of {files} confirms the change for each finding listed here, '
        'and the tests that cover {them} pass.'
    ),
    mixed=(
        'The checker findings listed here no longer appear when the checkers rerun on '
        '{files}, a new read confirms the change for the instruction and review findings, '
        'and the tests that cover {them} pass.'
    ),
)
TEST_DONE_CRITERIA = DoneCriteria(
    checked='The findings listed here no longer appear in {checkers}, and the tests pass.',
    reread=(
        'A new read of {files} confirms the change for each finding listed here, '
        'and the tests pass.'
    ),
    mixed=(
        'The checker findings listed here no longer appear in {checkers}, '
        'a new read confirms the change for the instruction and review findings, '
        'and the tests pass.'
    ),
)


def describe_fix(finding: Finding) -> str:
    matched = f'; matched: {finding.matched}' if finding.matched else ''
    replacement = f' -> {finding.write}' if finding.write else ''
    reference = f' ({finding.docs})' if finding.docs else ''
    location = f'{finding.path}:{finding.line}'
    return f'{location} {finding.rule}: {finding.message}{matched}{replacement}{reference}'


def describe_rule(rule: str, count: int, findings: Sequence[Finding]) -> str:
    messages = {finding.message for finding in findings if finding.rule == rule}
    if len(messages) != 1:
        return f'- {rule} ({count})'

    [message] = messages
    return f'- {rule} ({count}): {message}'


def describe_behavior(lead: str, findings: Sequence[Finding]) -> str:
    rule_counts = Counter(map(attrgetter('rule'), findings))
    rule_lines = (
        describe_rule(rule, count, findings) for rule, count in sorted(rule_counts.items())
    )
    return '\n'.join(chain([lead], rule_lines))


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


def has_no_module_under_test(path: str, findings: Sequence[Finding]) -> bool:
    file_path = PurePosixPath(path)
    is_test_module = file_path.match('test_*.py') or file_path.match('*_test.py')
    layout_rules = SUITE_LAYOUT_RULES.intersection(map(attrgetter('rule'), findings))
    return not is_test_module or bool(layout_rules)


@dataclass(slots=True, kw_only=True, frozen=True)
class SliceLimits:
    max_files: int = 5
    max_findings: int = 20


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
        slice_filler = SliceFiller(
            max_files=self.limits.max_files, max_findings=self.limits.max_findings
        )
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
