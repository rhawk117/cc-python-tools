from collections import Counter
from dataclasses import replace
from typing import TYPE_CHECKING

import msgspec
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.findings.planning import FixPlanner
from worker_orchestration.testing.findings import (
    create_record,
    finding_paths,
    open_errors,
)
from worker_orchestration.testing.projects import (
    TEST_MODULE_PATHS,
    Project,
    find_holder,
    projects,
    two_tests_of_one_module,
)

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.plans import PlannedWork

TRACKED_PATHS = frozenset({
    'src/pkg/a.py',
    'src/pkg/b.py',
    'src/other/pkg/b.py',
    'tests/unit/test_a.py',
})


def create_planner(record: FindingsRecord) -> FixPlanner:
    return FixPlanner(
        record=record,
        module_locator=ModuleLocator(tracked_paths=TRACKED_PATHS, test_paths=record.test_paths),
        test_sources={'tests/unit/test_a.py': 'from pkg.a import read_upload\n'},
    )


def plan_every_finding(record: FindingsRecord) -> PlannedWork:
    return create_planner(record).create_fix_plan(record.findings)


class TestFixPlanner:
    @given(project=projects)
    def test_each_picked_file_gets_exactly_one_slice(self, *, project: Project) -> None:
        plan = project.plan()
        planned = Counter(path for item in plan.slices for path in item.files)
        assert planned == Counter(project.picked_paths)

    @given(project=projects)
    def test_each_finding_is_listed_once_in_the_slice_of_its_file(
        self, *, project: Project
    ) -> None:
        plan = project.plan()
        listed = Counter(
            (item.name, line.split(' ', 1)[0]) for item in plan.slices for line in item.findings
        )
        assert listed == Counter(
            (holder.name, f'{finding.path}:{finding.line}')
            for finding in project.picked
            if (holder := find_holder(plan, finding.path))
        )

    @given(project=projects)
    def test_a_finding_line_holds_its_message_and_matched_code(self, *, project: Project) -> None:
        plan = project.plan()
        lines = {line.split(' ', 1)[0]: line for item in plan.slices for line in item.findings}
        incomplete = {
            (finding.number, text)
            for finding in project.picked
            for text in (finding.message, finding.matched)
            if text not in lines[f'{finding.path}:{finding.line}']
        }
        assert not incomplete

    @given(project=projects)
    @example(
        project=Project(finding_counts={'tests/conftest.py': 1, 'tests/unit/helpers.py': 1})
    ).via('test-support files')
    def test_only_test_modules_go_to_the_test_writer(self, *, project: Project) -> None:
        plan = project.plan()
        routed = {(path, item.agent) for item in plan.slices for path in item.files}
        assert routed == {
            (path, 'hypothetically' if path in TEST_MODULE_PATHS else 'pip-squeak')
            for path in project.picked_paths
        }

    @given(project=projects)
    @example(project=two_tests_of_one_module).via('module with picked findings')
    @example(
        project=replace(two_tests_of_one_module, unpicked=frozenset({'src/pkg/alpha.py'}))
    ).via('module whose findings were not picked')
    def test_a_test_slice_runs_after_the_slice_of_its_module(self, *, project: Project) -> None:
        plan = project.plan()
        expected = {}
        for item in plan.slices:
            module = project.find_module(item.files[0])
            holder = find_holder(plan, module) if module else None
            expected[item.name] = (holder.name,) if holder else ()
        assert {item.name: tuple(item.after) for item in plan.slices} == expected

    @given(rule=st.sampled_from(('required-profiles', 'tier-directory', 'assert-rewrite')))
    def test_suite_layout_findings_go_to_pip_squeak(self, *, rule: str) -> None:
        draft = FindingDraft(
            source='test-idioms',
            path='tests/unit/test_a.py',
            line=1,
            rule=rule,
            severity='error',
            message='layout',
        )
        plan = plan_every_finding(create_record([draft]))
        agents = {item.agent for item in plan.slices}
        assert agents == {'pip-squeak'}


class TestDoneWhen:
    checker_sources = st.sampled_from(('python-idioms', 'test-idioms', 'suite-audit'))
    read_sources = st.sampled_from(('instructions', 'review'))

    def plan_one_file(self, path: str, *sources: str) -> str:
        draft = FindingDraft(
            source='review',
            path=path,
            line=1,
            rule='feature-envy',
            severity='warning',
            message='judged',
        )
        drafts = [msgspec.structs.replace(draft, source=source) for source in sources]
        [work_slice] = plan_every_finding(create_record(drafts)).slices
        return work_slice.done_when

    @given(path=finding_paths, source=read_sources)
    def test_a_read_finding_ends_on_a_new_read(self, *, path: str, source: str) -> None:
        done_when = self.plan_one_file(path, source)
        assert 'new read' in done_when.lower()

    @given(path=finding_paths, source=read_sources)
    def test_a_read_finding_waits_for_no_checker(self, *, path: str, source: str) -> None:
        done_when = self.plan_one_file(path, source)
        assert 'no longer appear' not in done_when

    @given(path=finding_paths, source=checker_sources)
    def test_a_checker_finding_ends_on_a_rerun(self, *, path: str, source: str) -> None:
        assert 'new read' not in self.plan_one_file(path, source).lower()

    @given(draft=open_errors, source=read_sources)
    def test_a_mixed_step_says_both(self, *, draft: FindingDraft, source: str) -> None:
        done_when = self.plan_one_file(draft.path, draft.source, source)
        said = {text for text in ('no longer appear', 'a new read') if text in done_when}
        assert said == {'no longer appear', 'a new read'}


class TestModuleLocator:
    @pytest.fixture
    def locator(self) -> ModuleLocator:
        return ModuleLocator(tracked_paths=TRACKED_PATHS, test_paths=frozenset())

    def test_an_import_resolves_to_its_tracked_module(self, locator: ModuleLocator) -> None:
        module = locator.locate_module('from pkg.a import read_upload\n')
        assert module == 'src/pkg/a.py'

    def test_an_ambiguous_import_resolves_to_nothing(self, locator: ModuleLocator) -> None:
        assert locator.locate_module('import pkg.b\n') is None

    def test_a_test_that_does_not_parse_resolves_to_nothing(self, locator: ModuleLocator) -> None:
        assert locator.locate_module('def test_broken(:\n') is None
