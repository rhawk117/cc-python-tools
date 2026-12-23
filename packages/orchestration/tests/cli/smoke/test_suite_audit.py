from typing import TYPE_CHECKING

import pytest
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.testing.suite_runs import (
    COLON_TEST,
    SOURCE_FILE,
    TEST_FILE,
    copy_harness,
    create_measured_harness,
    create_suite_audit_harness,
)

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.testing.suite_runs import SuiteAuditHarness


@pytest.fixture
def audit(tmp_path: Path) -> SuiteAuditHarness:
    return create_suite_audit_harness(tmp_path.joinpath('repo'))


@pytest.fixture
def scanned(audit: SuiteAuditHarness) -> SuiteAuditHarness:
    audit.run_command('preflight')
    audit.run_command('scan')
    return audit


@pytest.fixture
def triaged(scanned: SuiteAuditHarness) -> SuiteAuditHarness:
    scanned.answer_readers()
    return scanned


@pytest.fixture(scope='module')
def measured_template(tmp_path_factory: pytest.TempPathFactory) -> SuiteAuditHarness:
    return create_measured_harness(tmp_path_factory.mktemp('measured').joinpath('repo'))


@pytest.fixture
def measured(measured_template: SuiteAuditHarness, tmp_path: Path) -> SuiteAuditHarness:
    return copy_harness(measured_template, tmp_path.joinpath('repo'))


@pytest.fixture
def approved(measured: SuiteAuditHarness) -> SuiteAuditHarness:
    measured.run_command('plan', '--pick', 'parametrize-table')
    measured.finish_plan()
    measured.run_command('approve')
    return measured


class TestPreflight:
    def test_a_ready_repository_starts_a_run(self, audit: SuiteAuditHarness) -> None:
        result = audit.run_command('preflight')
        assert result.exit_code == ExitCode.CLEAN

    def test_the_tests_that_pin_bugs_are_listed(self, audit: SuiteAuditHarness) -> None:
        output = audit.run_command('preflight').output
        missing = {
            name
            for name in ('test_quantity_is_a_number', 'test_a_sku_may_hold_a_colon')
            if name not in output
        }
        assert not missing

    def test_every_blocker_is_reported_at_once(self, audit: SuiteAuditHarness) -> None:
        audit.sample.write_files({'uv.lock': '[[package]]\nname = "pytest"\n', '.gitignore': ''})
        audit.replace_in_tests('("b", 2)', '("b", 3)')
        output = audit.run_command('preflight').output
        blockers = ('uv add --dev hypothesis', 'uncommitted', 'worktrees', '1 test(s) fail')
        assert not {blocker for blocker in blockers if blocker not in output}

    def test_a_blocked_preflight_starts_no_run(self, audit: SuiteAuditHarness) -> None:
        audit.replace_in_tests('("b", 2)', '("b", 3)')
        audit.run_command('preflight')
        assert audit.run_command('scan').exit_code == ExitCode.CANNOT_RUN

    def test_a_run_in_progress_is_not_overwritten(self, scanned: SuiteAuditHarness) -> None:
        assert scanned.run_command('preflight').exit_code == ExitCode.CANNOT_RUN

    def test_a_fresh_run_drops_the_old_one(self, scanned: SuiteAuditHarness) -> None:
        scanned.run_command('preflight', '--fresh')
        assert 'next: suite-audit scan' in scanned.run_command('status').output


class TestTriage:
    def test_a_scan_finds_the_table_and_the_round_trip(self, scanned: SuiteAuditHarness) -> None:
        rules = {finding.rule for finding in scanned.read_record().findings}
        assert rules == {'parametrize-table', 'round-trip'}

    def test_a_scan_after_the_readers_started_is_refused(self, triaged: SuiteAuditHarness) -> None:
        assert triaged.run_command('scan').exit_code == ExitCode.CANNOT_RUN

    def test_each_reader_has_a_question_file(self, scanned: SuiteAuditHarness) -> None:
        scanned.run_command('triage')
        questions = scanned.state_folder.joinpath('readers').glob('*.md')
        listed = {
            path for question in questions for path in question.read_text('utf-8').splitlines()
        }
        assert {f'- {SOURCE_FILE}', f'- {TEST_FILE}'} <= listed

    def test_an_answered_reader_is_not_sent_again(self, scanned: SuiteAuditHarness) -> None:
        scanned.run_command('triage')
        scanned.run_command('answered', '1')
        assert '001.md' not in scanned.run_command('triage').output

    def test_an_unknown_reader_is_refused(self, triaged: SuiteAuditHarness) -> None:
        assert triaged.run_command('answered', '9').exit_code == ExitCode.CANNOT_RUN


class TestAdd:
    @pytest.mark.regression
    def test_a_round_trip_with_one_subject_is_refused(self, scanned: SuiteAuditHarness) -> None:
        result = scanned.add_candidate(SOURCE_FILE, 'round-trip', 'encode_order')
        assert result.exit_code == ExitCode.CANNOT_RUN

    @pytest.mark.regression
    def test_a_test_rewrite_on_source_is_refused(self, scanned: SuiteAuditHarness) -> None:
        result = scanned.add_candidate(SOURCE_FILE, 'example-cluster', 'decode_order')
        assert result.exit_code == ExitCode.CANNOT_RUN

    def test_a_test_that_pins_a_bug_is_refused(self, scanned: SuiteAuditHarness) -> None:
        result = scanned.add_candidate(TEST_FILE, 'weak-test', 'test_a_sku_may_hold_a_colon')
        assert 'pins a fixed bug' in result.error

    def test_a_name_the_file_lacks_is_refused(self, scanned: SuiteAuditHarness) -> None:
        result = scanned.add_candidate(TEST_FILE, 'weak-test', 'test_nothing')
        assert 'does not define test_nothing' in result.error

    @pytest.mark.regression
    def test_one_subject_option_takes_several_names(self, scanned: SuiteAuditHarness) -> None:
        names = ('encode_order', 'decode_order')
        scanned.run_command(
            'add',
            '--path',
            SOURCE_FILE,
            '--rule',
            'property',
            '--message',
            'x',
            '--subject',
            *names,
        )
        added = {tuple(finding.subjects) for finding in scanned.read_record().findings}
        assert names in added

    def test_a_property_on_source_plans_a_new_test_file(self, triaged: SuiteAuditHarness) -> None:
        triaged.add_candidate(SOURCE_FILE, 'property', 'decode_order')
        triaged.run_command('plan', '--pick', 'property')
        [work_slice] = triaged.read_plan().slices
        assert set(work_slice.files) == {'tests/unit/shop/test_codec_properties.py'}


class TestPlan:
    def test_a_plan_waits_for_every_reader(self, scanned: SuiteAuditHarness) -> None:
        scanned.run_command('triage')
        assert 'have not answered' in scanned.run_command('plan', '--pick', 'all').error

    def test_a_plan_waits_for_the_measurements(self, triaged: SuiteAuditHarness) -> None:
        assert SOURCE_FILE in triaged.run_command('plan', '--pick', 'all').error

    def test_measuring_finds_the_tests_no_fault_needs(self, measured: SuiteAuditHarness) -> None:
        dead = measured.list_subjects('dead-weight')
        assert dead & {'test_encode', 'test_encode_again'}

    def test_a_test_that_pins_a_bug_is_never_dead(self, measured: SuiteAuditHarness) -> None:
        pinned = {'test_quantity_is_a_number', 'test_a_sku_may_hold_a_colon'}
        assert pinned.isdisjoint(measured.list_subjects('dead-weight'))

    def test_a_sampled_module_proposes_no_deletion(self, triaged: SuiteAuditHarness) -> None:
        triaged.run_command('measure', '--max-mutants', '1')
        assert not triaged.list_subjects('dead-weight')

    def test_an_unfinished_plan_is_not_approved(self, measured: SuiteAuditHarness) -> None:
        measured.run_command('plan', '--pick', 'parametrize-table')
        assert 'FILL IN' in measured.run_command('approve').error


class TestCompare:
    def test_an_unapproved_plan_is_not_compared(self, triaged: SuiteAuditHarness) -> None:
        assert triaged.run_command('compare').exit_code == ExitCode.CANNOT_RUN

    def test_an_unchanged_suite_is_no_worse(self, approved: SuiteAuditHarness) -> None:
        assert approved.run_command('compare').exit_code == ExitCode.CLEAN

    def test_losing_a_check_and_a_regression_test_is_worse(
        self, approved: SuiteAuditHarness
    ) -> None:
        approved.replace_in_tests(COLON_TEST, '')
        approved.replace_in_tests('f"{sku}:1"', 'encode_order(sku, 1)')
        approved.replace_in_tests('== "c:1"', '== encode_order("c", 1)')
        output = approved.run_command('compare').output
        reported = ('regression test gone', f'no longer caught: {SOURCE_FILE}')
        assert not {problem for problem in reported if problem not in output}

    def test_a_clean_comparison_ends_the_run(self, approved: SuiteAuditHarness) -> None:
        approved.run_command('compare')
        assert 'next: report to the user' in approved.run_command('status').output
