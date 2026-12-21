from collections import Counter
from typing import TYPE_CHECKING

from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.findings.domain import FindingDraft
from worker_orchestration.findings.planning import FixPlanner, ModuleLocator

from tests.orchestration.support.findings import (
    create_record,
    findings_records,
)

if TYPE_CHECKING:
    from worker_orchestration.findings.domain import FindingsRecord
    from worker_orchestration.plans.domain import WorkPlan

TRACKED_PATHS = frozenset({
    'src/pkg/a.py',
    'src/pkg/b.py',
    'src/other/pkg/b.py',
    'tests/unit/test_a.py',
})
TEST_SOURCES = {'tests/unit/test_a.py': 'from pkg.a import read_upload\n'}


def create_planner(record: FindingsRecord) -> FixPlanner:
    return FixPlanner(
        record=record,
        module_locator=ModuleLocator(tracked_paths=TRACKED_PATHS, test_paths=record.test_paths),
        test_sources=TEST_SOURCES,
    )


def plan_every_finding(record: FindingsRecord) -> WorkPlan:
    return create_planner(record).create_fix_plan(record.findings)


class TestFixPlanner:
    @given(record=findings_records())
    def test_each_file_gets_exactly_one_slice(self, *, record: FindingsRecord) -> None:
        plan = plan_every_finding(record)
        planned = Counter(path for item in plan.slices for path in item.files)
        assert planned == Counter({finding.path for finding in record.findings})

    @given(record=findings_records())
    def test_every_finding_reaches_a_brief(self, *, record: FindingsRecord) -> None:
        plan = plan_every_finding(record)
        briefed = sum(len(item.findings) for item in plan.slices)
        assert briefed == len(record.findings)

    @given(record=findings_records())
    def test_test_files_go_to_the_test_writer(self, *, record: FindingsRecord) -> None:
        plan = plan_every_finding(record)
        misrouted = {
            item.name
            for item in plan.slices
            if item.writes_tests != set(item.files).issubset(record.test_paths)
        }
        assert not misrouted

    @given(record=findings_records())
    def test_a_test_slice_runs_after_its_module_slice(self, *, record: FindingsRecord) -> None:
        plan = plan_every_finding(record)
        planned_paths = plan.planned_files
        unordered = {
            item.name
            for item in plan.slices
            if item.writes_tests and item.module in planned_paths and not item.after
        }
        assert not unordered

    @given(rule=st.sampled_from(('required-profiles', 'tier-directory', 'assert-rewrite')))
    def test_suite_layout_findings_go_to_python_worker(self, *, rule: str) -> None:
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
        assert agents == {'python-worker'}


class TestModuleLocator:
    def test_an_import_resolves_to_its_tracked_module(self) -> None:
        locator = ModuleLocator(tracked_paths=TRACKED_PATHS, test_paths=frozenset())
        module = locator.locate_module('from pkg.a import read_upload\n')
        assert module == 'src/pkg/a.py'

    def test_an_ambiguous_import_resolves_to_nothing(self) -> None:
        locator = ModuleLocator(tracked_paths=TRACKED_PATHS, test_paths=frozenset())
        assert locator.locate_module('import pkg.b\n') is None

    def test_a_test_that_does_not_parse_resolves_to_nothing(self) -> None:
        locator = ModuleLocator(tracked_paths=TRACKED_PATHS, test_paths=frozenset())
        assert locator.locate_module('def test_broken(:\n') is None
