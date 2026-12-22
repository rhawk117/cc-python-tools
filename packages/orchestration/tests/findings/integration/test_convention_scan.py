from typing import TYPE_CHECKING

import pytest
from test_harness.config import ProjectConfig
from worker_orchestration.findings.scan import ConventionScanner

if TYPE_CHECKING:
    from test_harness.testing.repositories import SampleRepository
    from worker_orchestration.findings.domain import FindingsRecord
    from worker_orchestration.workspace.repository import GitWorkspace


@pytest.fixture
def record(workspace: GitWorkspace) -> FindingsRecord:
    scanner = ConventionScanner(workspace=workspace, project=ProjectConfig())
    python_files = scanner.python_scope.resolve_scope([], None)
    assert isinstance(python_files, list)
    return scanner.scan_files(python_files)


class TestConventionScan:
    def test_source_files_go_through_the_python_idioms(self, record: FindingsRecord) -> None:
        source_rules = {
            (finding.path, finding.rule)
            for finding in record.findings
            if finding.source == 'python-idioms'
        }
        assert ('src/demo/urls.py', 'length-minus-one-index') in source_rules

    def test_test_files_go_through_the_test_idioms(self, record: FindingsRecord) -> None:
        test_rules = {
            (finding.path, finding.rule)
            for finding in record.findings
            if finding.source == 'test-idioms'
        }
        assert ('tests/unit/demo/test_urls.py', 'no-parametrize') in test_rules

    def test_test_findings_carry_the_docs_of_their_rule(self, record: FindingsRecord) -> None:
        docs = {finding.docs for finding in record.findings if finding.rule == 'no-parametrize'}
        assert docs == {'https://hypothesis.readthedocs.io/en/latest/reference/api.html'}

    def test_test_files_are_told_apart_from_source(self, record: FindingsRecord) -> None:
        assert record.test_paths == {'tests/unit/demo/test_urls.py'}

    def test_scoped_instructions_govern_the_files_their_globs_match(
        self, record: FindingsRecord
    ) -> None:
        governed = record.instruction_files['.github/instructions/python.instructions.md']
        assert set(governed) == {'src/demo/__init__.py', 'src/demo/urls.py'}

    def test_an_agents_file_governs_its_folder(self, record: FindingsRecord) -> None:
        governed = record.instruction_files['src/demo/AGENTS.md']
        assert set(governed) == {'src/demo/__init__.py', 'src/demo/urls.py'}


class TestUnparsableTests:
    def test_a_test_file_that_does_not_parse_is_recorded_by_relative_path(
        self, sample: SampleRepository, workspace: GitWorkspace
    ) -> None:
        sample.write_files({'tests/unit/demo/test_broken.py': 'def test_broken(:\n'})
        scanner = ConventionScanner(workspace=workspace, project=ProjectConfig())
        broken_file = sample.root.joinpath('tests/unit/demo/test_broken.py')
        record = scanner.scan_files([broken_file])
        paths = {finding.path for finding in record.findings}
        assert paths == {'tests/unit/demo/test_broken.py'}


class TestConventionChoice:
    def test_the_project_choice_reports_no_plugin_finding(self, workspace: GitWorkspace) -> None:
        scanner = ConventionScanner(
            workspace=workspace, project=ProjectConfig(), conventions='project'
        )
        python_files = scanner.python_scope.resolve_scope([], None)
        assert isinstance(python_files, list)
        record = scanner.scan_files(python_files)
        assert record.findings == ()

    def test_the_project_choice_still_lists_the_instruction_files(
        self, workspace: GitWorkspace
    ) -> None:
        scanner = ConventionScanner(
            workspace=workspace, project=ProjectConfig(), conventions='project'
        )
        python_files = scanner.python_scope.resolve_scope([], None)
        assert isinstance(python_files, list)
        record = scanner.scan_files(python_files)
        governed = record.instruction_files['src/demo/AGENTS.md']
        assert set(governed) == {'src/demo/__init__.py', 'src/demo/urls.py'}

    def test_the_plugin_where_silent_choice_keeps_the_plugin_findings(
        self, workspace: GitWorkspace
    ) -> None:
        scanner = ConventionScanner(
            workspace=workspace, project=ProjectConfig(), conventions='plugin-where-silent'
        )
        python_files = scanner.python_scope.resolve_scope([], None)
        assert isinstance(python_files, list)
        record = scanner.scan_files(python_files)
        sources = {finding.source for finding in record.findings}
        assert sources == {'python-idioms', 'test-idioms'}
