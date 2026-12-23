from typing import TYPE_CHECKING

import pytest
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.testing.command_runs import ConventionsHarness

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture
def conventions(tmp_path: Path) -> ConventionsHarness:
    sample = SampleRepository.create(tmp_path.joinpath('repo'))
    sample.commit_files(
        'initial import',
        {
            'src/demo/urls.py': ('def take_last(parts):\n    return parts[len(parts) - 1]\n'),
            'tests/unit/demo/test_urls.py': (
                'import pytest\n\nfrom demo.urls import take_last\n\n\n'
                "@pytest.mark.parametrize('parts', [['a'], ['a', 'b']])\n"
                'def test_take_last(parts):\n    assert take_last(parts) == parts[-1]\n'
            ),
        },
    )
    return ConventionsHarness(root=sample.root)


@pytest.fixture
def scanned(conventions: ConventionsHarness) -> ConventionsHarness:
    conventions.run_command('scan')
    return conventions


class TestScanAndPlan:
    @pytest.fixture
    def set_aside(self, scanned: ConventionsHarness) -> ConventionsHarness:
        scanned.run_command('leave', '1', '--reason', 'kept on purpose')
        return scanned

    def test_a_scan_with_open_findings_exits_one(self, conventions: ConventionsHarness) -> None:
        exit_code = conventions.run_command('scan').exit_code
        assert exit_code == ExitCode.PROBLEMS

    def test_a_scan_numbers_findings_from_both_checkers(
        self, conventions: ConventionsHarness
    ) -> None:
        conventions.run_command('scan')
        sources = {finding.source for finding in conventions.read_record().findings}
        assert sources == {'python-idioms', 'test-idioms'}

    def test_a_set_aside_finding_stays_out_of_the_plan(self, set_aside: ConventionsHarness) -> None:
        set_aside.run_command('plan', '--pick', 'all')
        picked = set(set_aside.read_record().picked)
        assert 1 not in picked

    def test_the_plan_orders_the_test_slice_after_its_module(
        self, scanned: ConventionsHarness
    ) -> None:
        scanned.run_command('plan', '--pick', 'all')
        test_slices = [item for item in scanned.read_plan().slices if item.writes_tests]
        assert {item.module for item in test_slices} == {'src/demo/urls.py'}

    def test_an_unknown_pick_cannot_run(self, scanned: ConventionsHarness) -> None:
        exit_code = scanned.run_command('plan', '--pick', '99').exit_code
        assert exit_code == ExitCode.CANNOT_RUN

    def test_planning_before_a_scan_cannot_run(self, conventions: ConventionsHarness) -> None:
        exit_code = conventions.run_command('plan', '--pick', 'all').exit_code
        assert exit_code == ExitCode.CANNOT_RUN


class TestVerify:
    @pytest.fixture
    def fixed(self, scanned: ConventionsHarness) -> ConventionsHarness:
        scanned.run_command('plan', '--pick', 'length-minus-one-index')
        scanned.root.joinpath('src/demo/urls.py').write_text(
            'def take_last(parts):\n    return parts[-1]\n', encoding='utf-8'
        )
        return scanned

    @pytest.fixture
    def planned(self, scanned: ConventionsHarness) -> ConventionsHarness:
        scanned.run_command('plan', '--pick', 'all')
        return scanned

    def test_a_fixed_finding_is_reported_fixed(self, fixed: ConventionsHarness) -> None:
        result = fixed.run_command('verify')
        assert result.exit_code == ExitCode.CLEAN
        assert 'Fixed: 1.' in result.output

    def test_an_untouched_finding_is_still_reported(self, planned: ConventionsHarness) -> None:
        exit_code = planned.run_command('verify').exit_code
        assert exit_code == ExitCode.PROBLEMS


class TestAdd:
    review = ('--source', 'review', '--evidence', 'reads parts twice', '--write', 'ask parts')

    def test_a_review_finding_needs_no_scan(self, conventions: ConventionsHarness) -> None:
        exit_code = conventions.add_finding(*self.review).exit_code
        assert exit_code == ExitCode.CLEAN

    def test_a_review_finding_is_saved_whole(self, conventions: ConventionsHarness) -> None:
        conventions.add_finding(*self.review)
        [finding] = conventions.read_record().findings
        saved = {
            'source': finding.source,
            'rule': finding.rule,
            'matched': finding.matched,
            'write': finding.write,
        }
        assert saved == {
            'source': 'review',
            'rule': 'feature-envy',
            'matched': 'reads parts twice',
            'write': 'ask parts',
        }

    def test_a_review_finding_appears_in_the_report(self, conventions: ConventionsHarness) -> None:
        conventions.add_finding(*self.review)
        output = conventions.run_command('report').output
        shown = ('feature-envy', '(review)', 'reads parts twice', 'ask parts')
        assert {text for text in shown if text not in output} == set()

    def test_a_review_finding_follows_the_scanned_ones(self, scanned: ConventionsHarness) -> None:
        numbers = scanned.read_record().numbers
        scanned.add_finding(*self.review)
        assert scanned.read_record().numbers == numbers | {max(numbers) + 1}

    def test_the_default_source_is_instructions(self, scanned: ConventionsHarness) -> None:
        scanned.add_finding('--instruction-file', 'CLAUDE.md')
        assert scanned.read_record().findings[-1].source == 'instructions'

    def test_instructions_without_a_file_are_refused(self, scanned: ConventionsHarness) -> None:
        location = ('--path', 'src/demo/urls.py', '--line', '2')
        result = scanned.run_command('add', *location, '--rule', 'naming', '--message', 'judged')
        assert result.exit_code == ExitCode.CANNOT_RUN
        assert '--instruction-file' in result.error


class TestScanConventionChoice:
    @pytest.fixture
    def project_plan(self, conventions: ConventionsHarness) -> ConventionsHarness:
        conventions.run_command('scan', '--conventions', 'project')
        conventions.add_finding('--instruction-file', 'CLAUDE.md')
        conventions.run_command('plan', '--pick', 'all')
        return conventions

    def test_verify_keeps_the_project_choice_of_the_scan(
        self, project_plan: ConventionsHarness
    ) -> None:
        result = project_plan.run_command('verify')
        assert result.exit_code == ExitCode.CLEAN
        assert 'New: 0.' in result.output

    def test_the_project_choice_reports_no_plugin_finding(
        self, conventions: ConventionsHarness
    ) -> None:
        exit_code = conventions.run_command('scan', '--conventions', 'project').exit_code
        sources = {finding.source for finding in conventions.read_record().findings}
        assert exit_code == ExitCode.CLEAN
        assert sources == set()

    def test_the_plugin_choice_reports_both_checkers(self, conventions: ConventionsHarness) -> None:
        exit_code = conventions.run_command('scan', '--conventions', 'plugin').exit_code
        sources = {finding.source for finding in conventions.read_record().findings}
        assert exit_code == ExitCode.PROBLEMS
        assert sources == {'python-idioms', 'test-idioms'}

    def test_the_plugin_where_silent_choice_reports_both_checkers(
        self, conventions: ConventionsHarness
    ) -> None:
        exit_code = conventions.run_command(
            'scan', '--conventions', 'plugin-where-silent'
        ).exit_code
        sources = {finding.source for finding in conventions.read_record().findings}
        assert exit_code == ExitCode.PROBLEMS
        assert sources == {'python-idioms', 'test-idioms'}
