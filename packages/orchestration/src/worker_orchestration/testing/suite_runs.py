"""Test support for suite-audit: a small shop repository an upgrade can run on.

The repository names its own interpreter as the test command, so no environment is built.
One of its tests pins a fixed bug by its marker and another was added by a fix commit.
Imported by the suite-audit smoke tests and the integration tests of the suites.
"""

import json
import shutil
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

import msgspec
import pygit2
from test_harness.testing.repositories import SampleRepository

from worker_orchestration.cli.suite_audit import main as run_suite_audit_main
from worker_orchestration.schemas.findings import FindingsRecord
from worker_orchestration.schemas.plans import PlannedWork
from worker_orchestration.testing.command_runs import CapturedStreams

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.testing.command_runs import CommandResult

CODEC = """\
def encode_order(sku, quantity):
    return f"{sku}:{quantity}"


def decode_order(text):
    sku, _, quantity = text.rpartition(":")
    return sku, int(quantity)
"""
CODEC_TESTS = """\
import pytest

from shop.codec import decode_order, encode_order


@pytest.mark.parametrize("sku", ["a", "b"])
def test_encode(sku):
    assert encode_order(sku, 1) == f"{sku}:1"


def test_encode_again():
    assert encode_order("c", 1) == "c:1"


def test_decode():
    assert decode_order("a:1") == ("a", 1)


@pytest.mark.regression
def test_quantity_is_a_number():
    assert decode_order("b:2") == ("b", 2)
"""
COLON_TEST = """\


def test_a_sku_may_hold_a_colon():
    assert decode_order("a:b:1") == ("a:b", 1)
"""
SHOP_FILES = {
    'uv.lock': '[[package]]\nname = "pytest"\n\n[[package]]\nname = "hypothesis"\n',
    'pyproject.toml': (
        '[project]\nname = "shop"\nversion = "0"\n\n[tool.pytest.ini_options]\n'
        'pythonpath = ["src"]\nmarkers = ["regression: pins a bug"]\n'
    ),
    '.gitignore': '/.claude/worktrees/\n__pycache__/\n.pytest_cache/\n.hypothesis/\n',
    '.property-tests.yaml': (
        f'mutation:\n  command: {json.dumps([sys.executable, "-m", "pytest"])}\n'
    ),
    'src/shop/__init__.py': 'from .codec import decode_order, encode_order\n',
    'src/shop/codec.py': CODEC,
    'tests/unit/shop/test_codec.py': CODEC_TESTS,
}
TEST_FILE = 'tests/unit/shop/test_codec.py'
SOURCE_FILE = 'src/shop/codec.py'


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteAuditHarness:
    sample: SampleRepository

    @property
    def root(self) -> Path:
        return self.sample.root

    @property
    def state_folder(self) -> Path:
        return self.root.joinpath('.python-agent-tools')

    def run_command(self, *arguments: str) -> CommandResult:
        streams = CapturedStreams()
        exit_code = run_suite_audit_main([*arguments, '--root', str(self.root)], std=streams.std)
        return streams.create_result(exit_code)

    def add_candidate(self, path: str, rule: str, *subjects: str) -> CommandResult:
        named = [option for subject in subjects for option in ('--subject', subject)]
        return self.run_command(
            'add', '--path', path, '--rule', rule, '--message', 'found by a reader', *named
        )

    def answer_readers(self) -> None:
        self.run_command('triage')
        self.run_command('answered', '1', '2')

    def read_record(self) -> FindingsRecord:
        record_path = self.state_folder.joinpath('audit.json')
        return msgspec.json.decode(record_path.read_bytes(), type=FindingsRecord)

    def list_subjects(self, rule: str) -> set[str]:
        findings = self.read_record().findings
        return {name for item in findings if item.rule == rule for name in item.subjects}

    def read_plan(self) -> PlannedWork:
        plan_path = self.state_folder.joinpath('plan.yaml')
        return msgspec.yaml.decode(plan_path.read_bytes(), type=PlannedWork)

    def finish_plan(self) -> None:
        plan_path = self.state_folder.joinpath('plan.yaml')
        plan_path.write_text(plan_path.read_text('utf-8').replace('FILL IN', 'Claim'), 'utf-8')

    def replace_in_tests(self, old: str, new: str) -> None:
        test_file = self.root.joinpath(TEST_FILE)
        test_file.write_text(test_file.read_text('utf-8').replace(old, new), 'utf-8')


def copy_harness(harness: SuiteAuditHarness, folder: Path) -> SuiteAuditHarness:
    shutil.copytree(harness.root, folder)
    repository = pygit2.Repository(str(folder))
    return SuiteAuditHarness(sample=SampleRepository(root=folder, repository=repository))


def create_measured_harness(folder: Path) -> SuiteAuditHarness:
    harness = create_suite_audit_harness(folder)
    harness.run_command('preflight')
    harness.run_command('scan')
    harness.answer_readers()
    harness.run_command('measure')
    return harness


def create_suite_audit_harness(folder: Path) -> SuiteAuditHarness:
    sample = SampleRepository.create(folder)
    sample.commit_files('feat: start the shop', SHOP_FILES)
    sample.commit_files('fix: keep colons in a sku', {TEST_FILE: CODEC_TESTS + COLON_TEST})
    return SuiteAuditHarness(sample=sample)
