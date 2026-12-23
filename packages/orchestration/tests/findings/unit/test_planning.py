from collections import Counter
from dataclasses import replace
from typing import TYPE_CHECKING

import msgspec
from hypothesis import example, given
from hypothesis import strategies as st
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.findings.planning import FixPlanner
from worker_orchestration.testing.findings import (
    create_record,
)
from worker_orchestration.testing.projects import (
    TEST_MODULE_PATHS,
    Project,
    create_draft,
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


def read_location(line: str) -> str:
    location, _, _ = line.partition(' ')
    return location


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
            (item.name, read_location(line)) for item in plan.slices for line in item.findings
        )
        assert listed == Counter(
            (holder.name, f'{finding.path}:{finding.line}')
            for finding in project.picked
            if (holder := find_holder(plan, finding.path))
        )

    @given(project=projects)
    def test_a_finding_line_holds_its_message_and_matched_code(self, *, project: Project) -> None:
        plan = project.plan()
        lines = {read_location(line): line for item in plan.slices for line in item.findings}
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

    @given(
        rule=st.sampled_from((
            'required-profiles',
            'tier-directory',
            'assert-rewrite',
            'ci-profile-parent',
        ))
    )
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

    @given(
        path=st.sampled_from((
            'src/pkg/a.py',
            'src/pkg/b.py',
            'tests/unit/test_a.py',
            'tests/conftest.py',
        ))
    )
    @example(path='tests/conftest.py').via('a test file without a module under test')
    def test_only_a_file_of_the_record_test_paths_is_routed_as_a_test(self, *, path: str) -> None:
        record = msgspec.structs.replace(
            create_record([create_draft(path, 1)]),
            test_paths=frozenset({'tests/unit/test_a.py', 'tests/conftest.py'}),
        )
        routed_file = create_planner(record).route_file(path, tuple(record.findings))
        agent = 'hypothetically' if path == 'tests/unit/test_a.py' else 'pip-squeak'
        assert routed_file.is_test is (path in record.test_paths)
        assert routed_file.agent == agent

    @given(project=projects)
    @example(project=Project(finding_counts={'tests/unit/test_beta.py': 1})).via(
        'a test module with no source read'
    )
    def test_a_test_writer_slice_names_its_module_and_tests(self, *, project: Project) -> None:
        plan = project.plan()
        described = {
            (item.name, item.module, tuple(item.tests)) for item in plan.slices if item.writes_tests
        }
        assert described == {
            (item.name, project.find_module(item.files[0]), tuple(item.files))
            for item in plan.slices
            if item.writes_tests
        }
