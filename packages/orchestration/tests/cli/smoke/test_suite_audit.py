import io
from dataclasses import dataclass
from typing import TYPE_CHECKING

import msgspec
import pytest
from python_idioms.adapters.console import StandardIO
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.cli.suite_audit import main
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.schemas.plans import PlannedWork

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
WORTH_REPORT = msgspec.json.encode({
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
})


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

    def read_plan(self) -> PlannedWork:
        plan_path = self.root.joinpath('.python-agent-tools', 'plan.yaml')
        return msgspec.yaml.decode(plan_path.read_bytes(), type=PlannedWork)

    def write_worth(self) -> Path:
        worth_path = self.root.joinpath('worth.json')
        worth_path.write_bytes(WORTH_REPORT)
        return worth_path


@pytest.fixture
def audit(tmp_path: Path) -> AuditRun:
    sample = SampleRepository.create(tmp_path.joinpath('repo'))
    sample.commit_files(
        'initial import',
        {'src/shop/codec.py': CODEC, 'tests/unit/shop/test_codec.py': CODEC_TESTS},
    )
    return AuditRun(root=sample.root)


@pytest.fixture
def scanned(audit: AuditRun) -> AuditRun:
    audit.run_command('scan')
    return audit


class TestScan:
    def test_a_scan_with_candidates_exits_one(self, audit: AuditRun) -> None:
        exit_code, _ = audit.run_command('scan')
        assert exit_code == ExitCode.PROBLEMS

    def test_a_scan_finds_the_table_and_the_round_trip(self, scanned: AuditRun) -> None:
        rules = {finding.rule for finding in scanned.read_record().findings}
        assert rules == {'parametrize-table', 'round-trip'}


class TestWorthAndPlan:
    def test_worth_adds_the_test_no_fault_needs(self, scanned: AuditRun) -> None:
        scanned.run_command('worth', str(scanned.write_worth()))
        dead = {
            tuple(finding.subjects)
            for finding in scanned.read_record().findings
            if finding.rule == 'dead-weight'
        }
        assert dead == {('test_encode',)}

    def test_worth_twice_adds_nothing_new(self, scanned: AuditRun) -> None:
        worth_path = str(scanned.write_worth())
        scanned.run_command('worth', worth_path)
        scanned.run_command('worth', worth_path)
        numbers = scanned.read_record().numbers
        assert numbers == {1, 2, 3}

    def test_a_missing_report_cannot_run(self, scanned: AuditRun) -> None:
        exit_code, _ = scanned.run_command('worth', 'missing.json')
        assert exit_code == ExitCode.CANNOT_RUN

    def test_the_plan_leaves_the_table_rewrite_to_finish(self, scanned: AuditRun) -> None:
        scanned.run_command('plan', '--pick', 'parametrize-table')
        [work_slice] = scanned.read_plan().slices
        assert work_slice.behavior.startswith('FILL IN')


class TestAdd:
    @pytest.mark.regression
    def test_a_round_trip_with_one_subject_is_refused(self, scanned: AuditRun) -> None:
        exit_code, _ = scanned.run_command(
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
    def test_a_test_rewrite_on_source_is_refused(self, scanned: AuditRun) -> None:
        exit_code, _ = scanned.run_command(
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

    def test_a_property_on_source_plans_a_new_test_file(self, scanned: AuditRun) -> None:
        scanned.run_command(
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
        scanned.run_command('plan', '--pick', 'property')
        [work_slice] = scanned.read_plan().slices
        [test_file] = work_slice.files
        assert test_file == 'tests/unit/shop/test_codec_properties.py'
