import io
import json
import sys
from dataclasses import dataclass
from difflib import unified_diff
from itertools import chain
from typing import TYPE_CHECKING

import pytest
from python_idioms.adapters.console import StandardIO
from test_harness.cli import main
from test_harness.schemas.domain_types import ExitCode
from test_harness.services.idioms.catalog import RuleCatalog
from test_harness.testing.repositories import SampleRepository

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


def assert_cannot_run(arguments: list[str], streams: CapturedStreams, message: str) -> None:
    exit_code = main(arguments, std=streams.std)
    assert exit_code == ExitCode.CANNOT_RUN
    assert message in streams.stderr.getvalue()


def create_mutants_arguments(root: Path, source: str, *, limit: int) -> list[str]:
    command = ('mutants', '--root', str(root), '--format', 'json', '--source', source)
    return list(chain(command, ('--max-mutants', str(limit), 'tests')))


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
        arguments = ['check', '--root', str(malformed_config)]
        assert_cannot_run(arguments, streams, '.property-tests.yaml')

    def test_disabled_rules_do_not_report(
        self, lenient_config: Path, streams: CapturedStreams
    ) -> None:
        exit_code = main(['check', '--root', str(lenient_config)], std=streams.std)
        assert exit_code == ExitCode.CLEAN

    def test_missing_target_stops_with_cannot_run(
        self, flawed_suite: Path, streams: CapturedStreams
    ) -> None:
        arguments = ['check', '--root', str(flawed_suite), 'no/such/dir']
        assert_cannot_run(arguments, streams, 'no such file or folder')


class TestRulesCommand:
    def test_table_names_every_bundled_rule(self, streams: CapturedStreams) -> None:
        main(['rules'], std=streams.std)
        table = streams.stdout.getvalue()
        rule_ids = {rule.name for rule in RuleCatalog.bundled().rules}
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

    @pytest.fixture
    def blocked_project(self, bounded_project: SampleRepository) -> SampleRepository:
        bounded_project.root.joinpath('.git', 'worktrees').write_text('', encoding='utf-8')
        return bounded_project

    def test_a_worktree_that_cannot_be_created_stops_with_one_line(
        self, blocked_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        arguments = create_mutants_arguments(blocked_project.root, 'lib.py', limit=self.limit)
        assert_cannot_run(arguments, streams, 'cannot create a scratch worktree')
        [_] = streams.stderr.getvalue().splitlines()

    def test_replay_without_a_scratch_worktree_is_refused_in_one_line(
        self, blocked_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        root = str(blocked_project.root)
        arguments = ['replay', '--root', root, '--grep', '^fix', 'tests']
        assert_cannot_run(arguments, streams, 'cannot create a scratch worktree')
        [_] = streams.stderr.getvalue().splitlines()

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
        arguments = create_mutants_arguments(bounded_project.root, 'lib.py', limit=self.limit)
        exit_code = main(arguments, std=streams.std)
        summary = json.loads(streams.stdout.getvalue())
        assert exit_code == ExitCode.CLEAN
        assert summary['mutants'] == self.limit

    def test_absolute_source_is_mutated_in_the_worktree_not_in_place(
        self, bounded_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        library = bounded_project.root.joinpath('lib.py')
        before = library.read_text(encoding='utf-8')
        arguments = create_mutants_arguments(bounded_project.root, str(library), limit=self.limit)
        exit_code = main(arguments, std=streams.std)
        summary = json.loads(streams.stdout.getvalue())
        assert exit_code == ExitCode.CLEAN
        assert summary['killed'] == self.limit
        current = library.read_text(encoding='utf-8')
        changes = list(unified_diff(before.splitlines(), current.splitlines()))
        assert not changes

    def test_source_outside_the_root_stops_with_cannot_run(
        self, bounded_project: SampleRepository, streams: CapturedStreams
    ) -> None:
        outside = str(bounded_project.root.parent.joinpath('elsewhere.py'))
        arguments = create_mutants_arguments(bounded_project.root, outside, limit=self.limit)
        assert_cannot_run(arguments, streams, 'outside the repository root')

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
        assert_cannot_run(arguments, streams, "no commit named 'nope'")

    def test_outside_a_repository_stops_with_cannot_run(
        self, tmp_path: Path, streams: CapturedStreams
    ) -> None:
        arguments = ['replay', '--root', str(tmp_path), '--commit', 'HEAD', 'tests']
        assert_cannot_run(arguments, streams, 'not inside a git repository')
