import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from xml.sax.saxutils import quoteattr

import pytest

if TYPE_CHECKING:
    from collections.abc import Sequence

pytestmark = pytest.mark.integration

REPOSITORY = Path(__file__).parents[2]
GITHUB_FOLDER = REPOSITORY.joinpath('.github')
SOURCE = 'packages/demo/src/demo/age.py'
TEST_FOLDER = 'packages/demo/tests/age/unit'
TEST_ID = 'packages.demo.tests.age.unit.test_age.TestAge::test_adult'
NODE_ID = f'{TEST_FOLDER}/test_age.py::TestAge::test_adult'
ISSUE_BODY_LIMIT = 65_536


@dataclass(slots=True, kw_only=True, frozen=True)
class Report:
    body: str
    outputs: dict[str, str]

    @property
    def needs_attention(self) -> bool:
        return self.outputs['needs-attention'] == 'true'


@dataclass(slots=True, kw_only=True, frozen=True)
class Night:
    failing_tests: Sequence[str] = ()
    failing_properties: Sequence[str] = ()
    survivors: Sequence[str] = ()
    measured: bool = True
    results: dict[str, str] = field(default_factory=dict)
    run_url: str = 'https://example.test/runs/1'


def render_junit(failing: Sequence[str]) -> str:
    cases = ['<testcase classname="packages.demo" name="test_passes"/>']
    for test_id in failing:
        classname, _, name = test_id.partition('::')
        cases.append(
            f'<testcase classname={quoteattr(classname)} name={quoteattr(name)}>'
            f'<failure message="assert 17 >= 18">{"traceback line " * 400}</failure></testcase>'
        )
    totals = f'tests="{len(cases)}" failures="{len(failing)}" errors="0" skipped="0" time="1"'
    return f'<testsuites><testsuite {totals}>{"".join(cases)}</testsuite></testsuites>'


@dataclass(slots=True, kw_only=True, frozen=True)
class NightlyHarness:
    root: Path

    @property
    def artifacts(self) -> Path:
        return self.root.joinpath('artifacts')

    def write(self, name: str, text: str) -> None:
        path = self.root.joinpath(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def write_artifacts(self, night: Night) -> None:
        self.write('artifacts/nightly-tests/junit.xml', render_junit(night.failing_tests))
        self.write('artifacts/nightly-properties/junit.xml', render_junit(night.failing_properties))
        if not night.measured:
            return
        summary = {
            'mutants': 10,
            'killed': 10 - len(night.survivors),
            'timed_out': 0,
            'survivors': list(night.survivors),
        }
        record = {
            'package': 'demo',
            'source': SOURCE,
            'tests': [TEST_FOLDER],
            'summary': summary,
        }
        self.write('artifacts/nightly-mutation-demo-1/demo-1.jsonl', json.dumps(record))

    def report(self, night: Night) -> Report:
        self.write_artifacts(night)
        self.write('outputs', '')
        results = dict.fromkeys(('TESTS_RESULT', 'PROPERTIES_RESULT', 'MUTATION_RESULT'), 'success')
        environment = {
            **os.environ,
            **results,
            **night.results,
            'GITHUB_OUTPUT': str(self.root.joinpath('outputs')),
            'PYTHONPATH': str(GITHUB_FOLDER.joinpath('actions', 'test-suite')),
        }
        command = [
            sys.executable,
            str(GITHUB_FOLDER.joinpath('scripts', 'nightly', 'report.py')),
            *('--artifacts', str(self.artifacts), '--output', str(self.root.joinpath('report.md'))),
            *('--score-floor', '80', '--run-url', night.run_url, '--sha', 'abc123', '--seed', '7'),
        ]
        subprocess.run(  # noqa: S603 - runs this repository's own report script
            command, cwd=self.root, env=environment, check=True
        )
        lines = self.root.joinpath('outputs').read_text(encoding='utf-8').splitlines()
        return Report(
            body=self.root.joinpath('report.md').read_text(encoding='utf-8'),
            outputs=dict(line.split('=', maxsplit=1) for line in lines),
        )


@pytest.fixture
def harness(tmp_path: Path) -> NightlyHarness:
    nightly = NightlyHarness(root=tmp_path)
    nightly.write('packages/demo/pyproject.toml', '')
    nightly.write(SOURCE, 'def is_adult(age: int) -> bool:\n    return age >= 18\n')
    nightly.write(f'{TEST_FOLDER}/test_age.py', '')
    return nightly


class TestNightlyReport:
    two_survivors = ('line 2: GtE -> Gt', 'line 2: 18 -> 19')
    three_survivors = (*two_survivors, 'line 2: return value -> return None')
    many_failures = tuple(f'{TEST_ID}_{number}' for number in range(400))

    def test_a_clean_night_needs_no_attention(self, harness: NightlyHarness) -> None:
        assert not harness.report(Night()).needs_attention

    def test_a_failing_test_comes_with_the_command_that_reruns_it(
        self, harness: NightlyHarness
    ) -> None:
        report = harness.report(Night(failing_tests=[TEST_ID]))

        assert report.needs_attention
        assert f'pytest --no-cov --randomly-seed=7 {NODE_ID}' in report.body

    def test_a_failing_property_reruns_under_the_nightly_profile_and_seed(
        self, harness: NightlyHarness
    ) -> None:
        report = harness.report(Night(failing_properties=[TEST_ID]))

        rerun = next(line for line in report.body.splitlines() if line.endswith(NODE_ID))
        assert rerun.startswith('HYPOTHESIS_PROFILE=nightly ')
        assert '--hypothesis-seed=7' in rerun

    def test_survivors_above_the_floor_are_listed_without_needing_attention(
        self, harness: NightlyHarness
    ) -> None:
        report = harness.report(Night(survivors=self.two_survivors))

        assert not report.needs_attention
        assert '\n'.join(self.two_survivors) in report.body

    def test_a_score_under_the_floor_needs_attention(self, harness: NightlyHarness) -> None:
        assert harness.report(Night(survivors=self.three_survivors)).needs_attention

    def test_a_file_no_shard_measured_is_named(self, harness: NightlyHarness) -> None:
        report = harness.report(Night(measured=False))

        assert report.needs_attention
        assert '- demo, 1 of 1 files: ' in report.body
        assert f'(`{SOURCE}`)' in report.body

    def test_a_job_that_broke_without_a_failing_test_needs_attention(
        self, harness: NightlyHarness
    ) -> None:
        assert harness.report(Night(results={'PROPERTIES_RESULT': 'failure'})).needs_attention

    def test_the_fingerprint_follows_the_failures_and_not_the_run(
        self, harness: NightlyHarness
    ) -> None:
        first = harness.report(Night(failing_tests=[TEST_ID]))
        repeated = harness.report(Night(failing_tests=[TEST_ID], run_url='https://example.test/2'))
        changed = harness.report(Night(failing_tests=[f'{TEST_ID}_again']))

        assert first.outputs['fingerprint'] == repeated.outputs['fingerprint']
        assert first.outputs['fingerprint'] != changed.outputs['fingerprint']

    def test_a_night_with_many_failures_still_fits_in_an_issue(
        self, harness: NightlyHarness
    ) -> None:
        night = Night(failing_tests=self.many_failures, failing_properties=self.many_failures)

        assert len(harness.report(night).body) < ISSUE_BODY_LIMIT
