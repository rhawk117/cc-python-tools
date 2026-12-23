from collections import Counter
from dataclasses import dataclass
from string import capwords
from typing import TYPE_CHECKING

import pytest
from hypothesis import given
from hypothesis import strategies as st
from test_harness.schemas.config import ProjectConfig
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.adapters.repository import GitWorkspace
from worker_orchestration.services.findings.scan import ConventionScanner
from worker_orchestration.testing.findings import describe_module, move_files, move_stages

if TYPE_CHECKING:
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.plans import ConventionChoice
    from worker_orchestration.testing.findings import MoveStage


def scan_python_scope(
    workspace: GitWorkspace, conventions: ConventionChoice | None = None
) -> FindingsRecord:
    scanner = ConventionScanner(
        workspace=workspace, project=ProjectConfig(), conventions=conventions
    )
    python_files = scanner.python_scope.resolve_scope([], None)
    assert isinstance(python_files, list)
    return scanner.scan_files(python_files)


def scan_written_files(
    tmp_path_factory: pytest.TempPathFactory,
    files: dict[str, str],
    conventions: ConventionChoice | None = None,
) -> FindingsRecord:
    sample = SampleRepository.create(tmp_path_factory.mktemp('scan'))
    sample.write_files(files)
    workspace = GitWorkspace.discover(sample.root)
    assert isinstance(workspace, GitWorkspace)
    return scan_python_scope(workspace, conventions)


def scan_after_a_move(
    tmp_path_factory: pytest.TempPathFactory, stage: MoveStage
) -> tuple[FindingsRecord, str]:
    sample = SampleRepository.create(tmp_path_factory.mktemp('moved'))
    sample.commit_files('initial import', {'src/demo/urls.py': describe_module('urls')})
    move_files(sample, {'src/demo/urls.py': 'src/demo/links.py'}, stage)
    workspace = GitWorkspace.discover(sample.root)
    assert isinstance(workspace, GitWorkspace)
    return scan_python_scope(workspace), str(sample.repository.head.target)


@dataclass(slots=True, kw_only=True, frozen=True)
class ParametrizedModule:
    preamble: int
    in_class: bool
    name: str
    padding: str

    @property
    def indent(self) -> str:
        return '    ' if self.in_class else ''

    @property
    def decorator(self) -> str:
        return f"@pytest.mark.parametrize('{self.name}', [1, 2])"

    @property
    def source(self) -> str:
        header = ['import pytest', *[''] * self.preamble]
        if self.in_class:
            header.append(f'class Test{capwords(self.name)}:')

        receiver = 'self, ' if self.in_class else ''
        body = [
            f'{self.indent}{self.decorator}{self.padding}',
            f'{self.indent}def test_{self.name}({receiver}{self.name}):',
            f'{self.indent}    assert {self.name}',
        ]
        return '\n'.join([*header, *body, ''])


identifiers = st.sampled_from(('parts', 'items', 'values', 'rows'))
parametrized_modules = st.builds(
    ParametrizedModule,
    preamble=st.integers(min_value=0, max_value=8),
    in_class=st.booleans(),
    name=identifiers,
    padding=st.sampled_from(('', '  ', '\t')),
)
last_item_modules = st.builds(
    'def test_last({0}):\n    assert {0}[len({0}) - 1]\n'.format, identifiers
)
unparsable_modules = st.builds(
    '{}{}\n'.format,
    st.sampled_from(('', 'import pytest\n\n', 'last = parts[len(parts) - 1]\n')),
    st.sampled_from(('def test_broken(:', 'class Test(', 'value = = 1', "name = 'open")),
)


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


class TestFilesUnderTests:
    path = 'tests/unit/demo/test_generated.py'
    other_path = 'tests/unit/demo/test_other.py'

    @given(source=last_item_modules)
    def test_a_source_idiom_in_a_test_file_is_reported_as_python_idioms(
        self, tmp_path_factory: pytest.TempPathFactory, *, source: str
    ) -> None:
        scanned = scan_written_files(tmp_path_factory, {self.path: source})
        sources = {
            (finding.path, finding.source)
            for finding in scanned.findings
            if finding.rule == 'length-minus-one-index'
        }
        assert sources == {(self.path, 'python-idioms')}

    @given(module=parametrized_modules, other=parametrized_modules)
    def test_a_test_finding_carries_the_stripped_line_it_points_at(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        *,
        module: ParametrizedModule,
        other: ParametrizedModule,
    ) -> None:
        files = {self.path: module.source, self.other_path: other.source}
        scanned = scan_written_files(tmp_path_factory, files)
        matched = {
            (finding.path, finding.matched)
            for finding in scanned.findings
            if finding.rule == 'no-parametrize'
        }
        assert matched == {(self.path, module.decorator), (self.other_path, other.decorator)}

    @given(module=parametrized_modules)
    def test_a_source_file_gets_no_finding_from_the_test_rules(
        self, tmp_path_factory: pytest.TempPathFactory, *, module: ParametrizedModule
    ) -> None:
        files = {self.path: module.source, 'src/demo/generated.py': module.source}
        scanned = scan_written_files(tmp_path_factory, files)
        flagged = {finding.path for finding in scanned.findings if finding.source == 'test-idioms'}
        assert flagged == {self.path}

    @given(source=unparsable_modules)
    def test_a_test_file_that_does_not_parse_is_reported_once(
        self, tmp_path_factory: pytest.TempPathFactory, *, source: str
    ) -> None:
        scanned = scan_written_files(tmp_path_factory, {self.path: source})
        assert Counter(finding.path for finding in scanned.findings) == {self.path: 1}

    @given(module=parametrized_modules, source=last_item_modules, broken=unparsable_modules)
    def test_the_project_choice_reports_nothing_for_any_test_file(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        *,
        module: ParametrizedModule,
        source: str,
        broken: str,
    ) -> None:
        files = {
            self.path: module.source,
            self.other_path: source,
            'tests/unit/demo/test_broken.py': broken,
        }
        scanned = scan_written_files(tmp_path_factory, files, 'project')
        assert scanned.findings == ()


class TestRecordedChoice:
    choices = st.sampled_from((None, 'project', 'plugin', 'plugin-where-silent'))

    @given(conventions=choices)
    def test_the_record_carries_the_conventions_choice_of_the_scanner(
        self, tmp_path_factory: pytest.TempPathFactory, *, conventions: ConventionChoice | None
    ) -> None:
        files = {'src/demo/urls.py': 'URLS = ()\n'}
        scanned = scan_written_files(tmp_path_factory, files, conventions)
        assert scanned.conventions == conventions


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


class TestRecordedCommit:
    @given(stage=move_stages)
    def test_a_scan_records_head_and_the_moves_it_does_not_hold(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        record, head = scan_after_a_move(tmp_path_factory, stage)
        moved = {'src/demo/urls.py': 'src/demo/links.py'}
        expected = {'left': moved, 'staged': moved, 'committed': {}}
        assert record.commit == head
        assert record.uncommitted_renames == expected[stage]

    def test_a_scan_before_the_first_commit_records_no_commit(
        self, tmp_path_factory: pytest.TempPathFactory
    ) -> None:
        scanned = scan_written_files(tmp_path_factory, {'src/demo/urls.py': 'URLS = ()\n'})
        assert scanned.commit is None
        assert scanned.uncommitted_renames == {}
