import io
import json
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from test_harness.cli import ExitCode, main
from test_harness.console import StandardIO
from test_harness.idioms.catalog import RuleCatalog

from tests.harness.support.repositories import SampleRepository

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class CapturedStreams:
    stdout: io.StringIO
    stderr: io.StringIO

    @property
    def std(self) -> StandardIO:
        return StandardIO(stdout=self.stdout, stderr=self.stderr)


@pytest.fixture
def streams() -> CapturedStreams:
    return CapturedStreams(stdout=io.StringIO(), stderr=io.StringIO())


class TestCheckCommand:
    @pytest.fixture
    def flawed_suite(self, tmp_path: Path) -> Path:
        tests = tmp_path.joinpath('tests', 'unit')
        tests.mkdir(parents=True)
        tests.joinpath('test_flawed.py').write_text(
            'import pytest\n'
            'from hypothesis import given, strategies as st\n\n\n'
            "@pytest.mark.parametrize('x', [1, 2])\n"
            'def test_table(x):\n'
            '    assert all(n > 0 for n in [x])\n\n\n'
            '@given(value=st.floats())\n'
            'def test_value(tmp_path, value):\n'
            '    pass\n',
            encoding='utf-8',
        )
        return tmp_path

    @pytest.fixture
    def malformed_config(self, flawed_suite: Path) -> Path:
        flawed_suite.joinpath('.property-tests.yaml').write_text('tiers: [unit\n', encoding='utf-8')
        return flawed_suite

    @pytest.fixture
    def lenient_config(self, flawed_suite: Path) -> Path:
        flawed_suite.joinpath('.property-tests.yaml').write_text(
            'rules:\n  disable: [no-parametrize, assert-all-any, given-function-fixture]\n',
            encoding='utf-8',
        )
        return flawed_suite

    def test_findings_fail_the_run_and_name_their_rules(
        self, flawed_suite: Path, streams: CapturedStreams
    ) -> None:
        arguments = ['check', '--root', str(flawed_suite), '--format', 'json']
        exit_code = main(arguments, std=streams.std)
        report = json.loads(streams.stdout.getvalue())
        found = {finding['rule_id'] for finding in report['findings']}
        assert exit_code == ExitCode.FINDINGS
        assert found == {
            'no-parametrize',
            'assert-all-any',
            'floats-allow-nan',
            'given-function-fixture',
        }

    def test_malformed_config_stops_with_cannot_run(
        self, malformed_config: Path, streams: CapturedStreams
    ) -> None:
        exit_code = main(['check', '--root', str(malformed_config)], std=streams.std)
        assert exit_code == ExitCode.CANNOT_RUN
        assert '.property-tests.yaml' in streams.stderr.getvalue()

    def test_disabled_rules_do_not_report(
        self, lenient_config: Path, streams: CapturedStreams
    ) -> None:
        exit_code = main(['check', '--root', str(lenient_config)], std=streams.std)
        assert exit_code == ExitCode.CLEAN

    def test_missing_target_stops_with_cannot_run(
        self, flawed_suite: Path, streams: CapturedStreams
    ) -> None:
        arguments = ['check', '--root', str(flawed_suite), 'no/such/dir']
        exit_code = main(arguments, std=streams.std)
        assert exit_code == ExitCode.CANNOT_RUN
        assert 'no such file or folder' in streams.stderr.getvalue()


class TestRulesCommand:
    def test_table_names_every_bundled_rule(self, streams: CapturedStreams) -> None:
        main(['rules'], std=streams.std)
        table = streams.stdout.getvalue()
        rule_ids = {rule.rule_id for rule in RuleCatalog.bundled().rules}
        missing = {rule_id for rule_id in rule_ids if rule_id not in table}
        assert not missing


class TestValueCommands:
    limit = 2

    @pytest.fixture
    def bounded_project(self, tmp_path: Path) -> SampleRepository:
        repository = SampleRepository.create(tmp_path.joinpath('project'))
        command = json.dumps([sys.executable, '-m', 'pytest'])
        repository.commit_files(
            'initial import',
            {
                'pyproject.toml': '[tool.pytest]\npythonpath = ["."]\n',
                '.property-tests.yaml': f'mutation:\n  command: {command}\n',
                'lib.py': 'def at_most(a, b):\n    return a < b\n',
                'tests/test_lib.py': 'from lib import at_most\n\n\n'
                'def test_equal_values_are_within_bound() -> None:\n'
                '    assert at_most(2, 2)\n',
            },
        )
        fixed = 'def at_most(a, b):\n    return a <= b\n'
        repository.commit_files('fix: inclusive bound', {'lib.py': fixed})
        return repository

    def mutants_arguments(self, root: Path, source: str) -> list[str]:
        return [
            *('mutants', '--root', str(root), '--format', 'json', '--source', source),
            *('--max-mutants', str(self.limit), 'tests'),
        ]

    def test_replay_reports_the_caught_fix(
        self, bounded_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        arguments = [
            'replay',
            '--root',
            str(bounded_project.root),
            '--grep',
            '^fix',
            'tests',
        ]
        exit_code = main(arguments, std=streams.std)
        assert exit_code == ExitCode.CLEAN
        assert 'caught: 1' in streams.stdout.getvalue()

    def test_mutants_stop_at_the_limit(
        self, bounded_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        arguments = self.mutants_arguments(bounded_project.root, 'lib.py')
        exit_code = main(arguments, std=streams.std)
        summary = json.loads(streams.stdout.getvalue())
        assert exit_code == ExitCode.CLEAN
        assert summary['mutants'] == self.limit

    def test_absolute_source_is_mutated_in_the_worktree_not_in_place(
        self, bounded_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        library = bounded_project.root.joinpath('lib.py')
        before = library.read_text(encoding='utf-8')
        arguments = self.mutants_arguments(bounded_project.root, str(library))
        exit_code = main(arguments, std=streams.std)
        summary = json.loads(streams.stdout.getvalue())
        assert exit_code == ExitCode.CLEAN
        assert summary['killed'] == self.limit
        assert library.read_text(encoding='utf-8') == before

    def test_source_outside_the_root_stops_with_cannot_run(
        self, bounded_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        outside = str(bounded_project.root.parent.joinpath('elsewhere.py'))
        exit_code = main(self.mutants_arguments(bounded_project.root, outside), std=streams.std)
        assert exit_code == ExitCode.CANNOT_RUN
        assert 'outside the repository root' in streams.stderr.getvalue()

    def test_unknown_commit_stops_with_cannot_run(
        self, bounded_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        arguments = [
            'replay',
            '--root',
            str(bounded_project.root),
            '--commit',
            'nope',
            'tests',
        ]
        exit_code = main(arguments, std=streams.std)
        assert exit_code == ExitCode.CANNOT_RUN
        assert "no commit named 'nope'" in streams.stderr.getvalue()

    def test_outside_a_repository_stops_with_cannot_run(
        self, tmp_path: Path, streams: CapturedStreams
    ) -> None:
        arguments = ['replay', '--root', str(tmp_path), '--commit', 'HEAD', 'tests']
        exit_code = main(arguments, std=streams.std)
        assert exit_code == ExitCode.CANNOT_RUN
        assert 'not inside a git repository' in streams.stderr.getvalue()
