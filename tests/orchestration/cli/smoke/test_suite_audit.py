import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

import msgspec
import pytest
from test_harness.console import StandardIO
from worker_orchestration.cli.suite_audit import ExitCode, main
from worker_orchestration.findings.domain import FindingsRecord
from worker_orchestration.plans.domain import WorkPlan

from tests.harness.support.repositories import SampleRepository

if TYPE_CHECKING:
    from pathlib import Path

CODEC = (
    'def encode_order(sku, quantity):\n    return f"{sku}:{quantity}"\n\n\n'
    'def decode_order(text):\n    sku, _, quantity = text.rpartition(":")\n'
    '    return sku, int(quantity)\n'
)
CODEC_TESTS = (
    'import pytest\n\nfrom shop.codec import decode_order, encode_order\n\n\n'
    "@pytest.mark.parametrize('sku', ['a', 'b'])\n"
    'def test_encode(sku):\n    assert encode_order(sku, 1) == f"{sku}:1"\n\n\n'
    'def test_decode():\n    assert decode_order("a:1") == ("a", 1)\n'
)
ENCODE_CASE = 'tests.unit.shop.test_codec::test_encode[a]'
DECODE_TEST = 'tests.unit.shop.test_codec::test_decode'
WORTH_REPORT = {
    'mutants': 2,
    'killed': 2,
    'timed_out': 0,
    'score': 1.0,
    'tests': [
        {'test': ENCODE_CASE, 'kills': 1, 'unique_kills': 0},
        {'test': DECODE_TEST, 'kills': 2, 'unique_kills': 1},
    ],
    'survivors': [],
    'outcomes': [
        {'label': 'line 2: return None', 'killed_by': [ENCODE_CASE, DECODE_TEST]},
        {'label': 'line 6: int -> str', 'killed_by': [DECODE_TEST]},
    ],
}


@dataclass(slots=True, kw_only=True, frozen=True)
class AuditRun:
    root: Path

    def run_command(self, *arguments: str) -> tuple[int, str]:
        stdout = io.StringIO()
        std = StandardIO(stdout=stdout, stderr=io.StringIO())
        exit_code = main([*arguments, '--root', str(self.root)], std=std)
        return exit_code, stdout.getvalue()

    def read_record(self) -> FindingsRecord:
        record_path = self.root.joinpath('.python-agent-tools', 'audit.json')
        return msgspec.json.decode(record_path.read_bytes(), type=FindingsRecord)

    def read_plan(self) -> WorkPlan:
        plan_path = self.root.joinpath('.python-agent-tools', 'plan.yaml')
        return msgspec.yaml.decode(plan_path.read_bytes(), type=WorkPlan)

    def write_worth(self) -> Path:
        worth_path = self.root.joinpath('worth.json')
        worth_path.write_bytes(msgspec.json.encode(WORTH_REPORT))
        return worth_path


@pytest.fixture
def audit(tmp_path: Path) -> AuditRun:
    sample = SampleRepository.create(tmp_path.joinpath('repo'))
    sample.commit_files(
        'initial import',
        {'src/shop/codec.py': CODEC, 'tests/unit/shop/test_codec.py': CODEC_TESTS},
    )
    return AuditRun(root=sample.root)


class TestScan:
    def test_a_scan_with_candidates_exits_one(self, audit: AuditRun) -> None:
        exit_code, _ = audit.run_command('scan')
        assert exit_code == ExitCode.CANDIDATES

    def test_a_scan_finds_the_table_and_the_round_trip(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        rules = {finding.rule for finding in audit.read_record().findings}
        assert rules == {'parametrize-table', 'round-trip'}


class TestWorthAndPlan:
    def test_worth_adds_the_test_no_fault_needs(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        audit.run_command('worth', str(audit.write_worth()))
        dead = {
            finding.subjects
            for finding in audit.read_record().findings
            if finding.rule == 'dead-weight'
        }
        assert dead == {('test_encode',)}

    def test_worth_twice_adds_nothing_new(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        worth_path = str(audit.write_worth())
        audit.run_command('worth', worth_path)
        audit.run_command('worth', worth_path)
        numbers = audit.read_record().numbers
        assert numbers == {1, 2, 3}

    def test_a_missing_report_cannot_run(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        exit_code, _ = audit.run_command('worth', 'missing.json')
        assert exit_code == ExitCode.CANNOT_RUN

    def test_the_plan_leaves_the_table_rewrite_to_finish(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        audit.run_command('plan', '--pick', 'parametrize-table')
        [work_slice] = audit.read_plan().slices
        assert work_slice.behavior.startswith('FILL IN')


class TestAdd:
    @pytest.mark.regression
    def test_a_round_trip_with_one_subject_is_refused(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        exit_code, _ = audit.run_command(
            'add',
            '--path',
            'src/shop/codec.py',
            '--line',
            '1',
            '--rule',
            'round-trip',
            '--message',
            'decode undoes encode',
            '--subject',
            'encode_order',
        )
        assert exit_code == ExitCode.CANNOT_RUN

    @pytest.mark.regression
    def test_a_test_rewrite_on_source_is_refused(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        exit_code, _ = audit.run_command(
            'add',
            '--path',
            'src/shop/codec.py',
            '--line',
            '1',
            '--rule',
            'example-cluster',
            '--message',
            'cases',
            '--subject',
            'test_decode',
        )
        assert exit_code == ExitCode.CANNOT_RUN

    def test_a_property_on_source_plans_a_new_test_file(self, audit: AuditRun) -> None:
        audit.run_command('scan')
        audit.run_command(
            'add',
            '--path',
            'src/shop/codec.py',
            '--line',
            '5',
            '--rule',
            'property',
            '--message',
            'decoded quantity is an int',
            '--subject',
            'decode_order',
        )
        audit.run_command('plan', '--pick', 'property')
        [work_slice] = audit.read_plan().slices
        [test_file] = work_slice.files
        assert test_file == 'tests/unit/shop/test_codec_properties.py'
