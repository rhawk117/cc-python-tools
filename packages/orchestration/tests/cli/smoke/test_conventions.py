import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

import msgspec
import pytest
from python_idioms.adapters.console import StandardIO
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.cli.conventions import main
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.schemas.plans import PlannedWork

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class ConventionsRun:
    root: Path

    def run_command(self, *arguments: str) -> tuple[int, str]:
        stdout = io.StringIO()
        std = StandardIO(stdout=stdout, stderr=io.StringIO())
        exit_code = main([*arguments, '--root', str(self.root)], std=std)
        return exit_code, stdout.getvalue()

    def run_refused(self, *arguments: str) -> tuple[int, str]:
        stderr = io.StringIO()
        std = StandardIO(stdout=io.StringIO(), stderr=stderr)
        exit_code = main([*arguments, '--root', str(self.root)], std=std)
        return exit_code, stderr.getvalue()

    def add_finding(self, *arguments: str) -> tuple[int, str]:
        location = ('--path', 'src/demo/urls.py', '--line', '2')
        return self.run_command(
            'add', *location, '--rule', 'feature-envy', '--message', 'judged', *arguments
        )

    def read_record(self) -> FindingsRecord:
        record_path = self.root.joinpath('.python-agent-tools', 'findings.json')
        return msgspec.json.decode(record_path.read_bytes(), type=FindingsRecord)

    def read_plan(self) -> PlannedWork:
        plan_path = self.root.joinpath('.python-agent-tools', 'plan.yaml')
        return msgspec.yaml.decode(plan_path.read_bytes(), type=PlannedWork)


@pytest.fixture
def conventions(tmp_path: Path) -> ConventionsRun:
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
    return ConventionsRun(root=sample.root)


@pytest.fixture
def scanned(conventions: ConventionsRun) -> ConventionsRun:
    conventions.run_command('scan')
    return conventions


class TestScanAndPlan:
    @pytest.fixture
    def set_aside(self, scanned: ConventionsRun) -> ConventionsRun:
        scanned.run_command('leave', '1', '--reason', 'kept on purpose')
        return scanned

    def test_a_scan_with_open_findings_exits_one(self, conventions: ConventionsRun) -> None:
        exit_code, _ = conventions.run_command('scan')
        assert exit_code == ExitCode.PROBLEMS

    def test_a_scan_numbers_findings_from_both_checkers(self, conventions: ConventionsRun) -> None:
        conventions.run_command('scan')
        sources = {finding.source for finding in conventions.read_record().findings}
        assert sources == {'python-idioms', 'test-idioms'}

    def test_a_set_aside_finding_stays_out_of_the_plan(self, set_aside: ConventionsRun) -> None:
        set_aside.run_command('plan', '--pick', 'all')
        picked = set(set_aside.read_record().picked)
        assert 1 not in picked

    def test_the_plan_orders_the_test_slice_after_its_module(self, scanned: ConventionsRun) -> None:
        scanned.run_command('plan', '--pick', 'all')
        test_slices = [item for item in scanned.read_plan().slices if item.writes_tests]
        assert {item.module for item in test_slices} == {'src/demo/urls.py'}

    def test_an_unknown_pick_cannot_run(self, scanned: ConventionsRun) -> None:
        exit_code, _ = scanned.run_command('plan', '--pick', '99')
        assert exit_code == ExitCode.CANNOT_RUN

    def test_planning_before_a_scan_cannot_run(self, conventions: ConventionsRun) -> None:
        exit_code, _ = conventions.run_command('plan', '--pick', 'all')
        assert exit_code == ExitCode.CANNOT_RUN


class TestVerify:
    @pytest.fixture
    def fixed(self, scanned: ConventionsRun) -> ConventionsRun:
        scanned.run_command('plan', '--pick', 'length-minus-one-index')
        scanned.root.joinpath('src/demo/urls.py').write_text(
            'def take_last(parts):\n    return parts[-1]\n', encoding='utf-8'
        )
        return scanned

    @pytest.fixture
    def planned(self, scanned: ConventionsRun) -> ConventionsRun:
        scanned.run_command('plan', '--pick', 'all')
        return scanned

    def test_a_fixed_finding_is_reported_fixed(self, fixed: ConventionsRun) -> None:
        exit_code, output = fixed.run_command('verify')
        assert exit_code == ExitCode.CLEAN
        assert 'Fixed: 1.' in output

    def test_an_untouched_finding_is_still_reported(self, planned: ConventionsRun) -> None:
        exit_code, _ = planned.run_command('verify')
        assert exit_code == ExitCode.PROBLEMS


class TestAdd:
    review = ('--source', 'review', '--evidence', 'reads parts twice', '--write', 'ask parts')

    def test_a_review_finding_needs_no_scan(self, conventions: ConventionsRun) -> None:
        exit_code, _ = conventions.add_finding(*self.review)
        assert exit_code == ExitCode.CLEAN

    def test_a_review_finding_is_saved_whole(self, conventions: ConventionsRun) -> None:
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

    def test_a_review_finding_appears_in_the_report(self, conventions: ConventionsRun) -> None:
        conventions.add_finding(*self.review)
        _, output = conventions.run_command('report')
        shown = ('feature-envy', '(review)', 'reads parts twice', 'ask parts')
        assert {text for text in shown if text not in output} == set()

    def test_a_review_finding_follows_the_scanned_ones(self, scanned: ConventionsRun) -> None:
        numbers = scanned.read_record().numbers
        scanned.add_finding(*self.review)
        assert scanned.read_record().numbers == numbers | {max(numbers) + 1}

    def test_the_default_source_is_instructions(self, scanned: ConventionsRun) -> None:
        scanned.add_finding('--instruction-file', 'CLAUDE.md')
        assert scanned.read_record().findings[-1].source == 'instructions'

    def test_instructions_without_a_file_are_refused(self, scanned: ConventionsRun) -> None:
        location = ('--path', 'src/demo/urls.py', '--line', '2')
        exit_code, error = scanned.run_refused(
            'add', *location, '--rule', 'naming', '--message', 'judged'
        )
        assert exit_code == ExitCode.CANNOT_RUN
        assert '--instruction-file' in error


class TestScanConventionChoice:
    @pytest.fixture
    def project_plan(self, conventions: ConventionsRun) -> ConventionsRun:
        conventions.run_command('scan', '--conventions', 'project')
        conventions.add_finding('--instruction-file', 'CLAUDE.md')
        conventions.run_command('plan', '--pick', 'all')
        return conventions

    def test_verify_keeps_the_project_choice_of_the_scan(
        self, project_plan: ConventionsRun
    ) -> None:
        exit_code, output = project_plan.run_command('verify')
        assert exit_code == ExitCode.CLEAN
        assert 'New: 0.' in output

    def test_the_project_choice_reports_no_plugin_finding(
        self, conventions: ConventionsRun
    ) -> None:
        exit_code, _ = conventions.run_command('scan', '--conventions', 'project')
        sources = {finding.source for finding in conventions.read_record().findings}
        assert exit_code == ExitCode.CLEAN
        assert sources == set()

    def test_the_plugin_choice_reports_both_checkers(self, conventions: ConventionsRun) -> None:
        exit_code, _ = conventions.run_command('scan', '--conventions', 'plugin')
        sources = {finding.source for finding in conventions.read_record().findings}
        assert exit_code == ExitCode.PROBLEMS
        assert sources == {'python-idioms', 'test-idioms'}

    def test_the_plugin_where_silent_choice_reports_both_checkers(
        self, conventions: ConventionsRun
    ) -> None:
        exit_code, _ = conventions.run_command('scan', '--conventions', 'plugin-where-silent')
        sources = {finding.source for finding in conventions.read_record().findings}
        assert exit_code == ExitCode.PROBLEMS
        assert sources == {'python-idioms', 'test-idioms'}
