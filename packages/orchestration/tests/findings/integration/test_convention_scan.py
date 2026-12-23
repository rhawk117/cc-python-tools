from typing import TYPE_CHECKING

import pytest
from test_harness.schemas.config import ProjectConfig
from worker_orchestration.services.findings.scan import ConventionScanner

if TYPE_CHECKING:
    from test_harness.testing.repositories import SampleRepository
    from worker_orchestration.adapters.repository import GitWorkspace
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.plans import ConventionChoice


def scan_python_scope(
    workspace: GitWorkspace, conventions: ConventionChoice | None = None
) -> FindingsRecord:
    scanner = ConventionScanner(
        workspace=workspace, project=ProjectConfig(), conventions=conventions
    )
    python_files = scanner.python_scope.resolve_scope([], None)
    assert isinstance(python_files, list)
    return scanner.scan_files(python_files)


@pytest.fixture
def record(workspace: GitWorkspace) -> FindingsRecord:
    return scan_python_scope(workspace)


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
    @pytest.fixture
    def broken_record(self, sample: SampleRepository, workspace: GitWorkspace) -> FindingsRecord:
        sample.write_files({'tests/unit/demo/test_broken.py': 'def test_broken(:\n'})
        scanner = ConventionScanner(workspace=workspace, project=ProjectConfig())
        return scanner.scan_files([sample.root.joinpath('tests/unit/demo/test_broken.py')])

    def test_a_test_file_that_does_not_parse_is_recorded_by_relative_path(
        self, broken_record: FindingsRecord
    ) -> None:
        paths = {finding.path for finding in broken_record.findings}
        assert paths == {'tests/unit/demo/test_broken.py'}


class TestConventionChoice:
    @pytest.fixture
    def project_record(self, workspace: GitWorkspace) -> FindingsRecord:
        return scan_python_scope(workspace, 'project')

    @pytest.fixture
    def where_silent_record(self, workspace: GitWorkspace) -> FindingsRecord:
        return scan_python_scope(workspace, 'plugin-where-silent')

    def test_the_project_choice_reports_no_plugin_finding(
        self, project_record: FindingsRecord
    ) -> None:
        assert project_record.findings == ()

    def test_the_project_choice_still_lists_the_instruction_files(
        self, project_record: FindingsRecord
    ) -> None:
        governed = project_record.instruction_files['src/demo/AGENTS.md']
        assert set(governed) == {'src/demo/__init__.py', 'src/demo/urls.py'}

    def test_the_plugin_where_silent_choice_keeps_the_plugin_findings(
        self, where_silent_record: FindingsRecord
    ) -> None:
        sources = {finding.source for finding in where_silent_record.findings}
        assert sources == {'python-idioms', 'test-idioms'}
