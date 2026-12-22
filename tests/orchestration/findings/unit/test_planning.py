from collections import Counter
from typing import TYPE_CHECKING

import msgspec
from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.findings.domain import FindingDraft
from worker_orchestration.findings.planning import FixPlanner, ModuleLocator

from tests.orchestration.support.findings import (
    create_record,
    finding_paths,
    findings_records,
    open_errors,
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
