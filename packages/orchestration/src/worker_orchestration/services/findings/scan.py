"""Runs both idiom checkers over a scan scope and numbers what they find.

Every Python file goes through the python-idioms catalog, and test files, as the
project's scope tells them apart, also go through the test-harness rules.
A finding keeps the severity of its rule; a file that does not parse is an error,
reported once. A test-idiom finding carries the source line it points at, stripped.
"""

from dataclasses import dataclass, field
from functools import reduce
from itertools import chain
from typing import TYPE_CHECKING

from python_idioms.services.checker import IdiomChecker as SourceIdiomChecker
from test_harness.services.idioms.catalog import RuleCatalog
from test_harness.services.idioms.checker import IdiomChecker as TestIdiomChecker
from test_harness.services.idioms.source import SourceLoader

from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord
from worker_orchestration.services.findings.instructions import InstructionCatalog
from worker_orchestration.services.findings.moved_files import find_uncommitted_renames
from worker_orchestration.services.python_scope import PythonScope

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence
    from pathlib import Path

    from python_idioms.schemas.reports import FindingReport
    from test_harness.schemas.config import ProjectConfig
    from test_harness.services.idioms.checker import CheckReport

    from worker_orchestration.adapters.repository import GitWorkspace
    from worker_orchestration.schemas.plans import ConventionChoice


def draft_source_finding(report: FindingReport, relative_path: str) -> FindingDraft:
    return FindingDraft(
        source='python-idioms',
        path=relative_path,
        line=report.line,
        rule=report.rule,
        severity=report.severity,
        message=report.intent,
        matched=report.matched,
        write=report.write,
        docs=report.docs,
    )


def read_source_lines(path: Path) -> list[str]:
    with path.open(encoding='utf-8') as source_file:
        return source_file.readlines()


def strip_source_line(source_lines: Sequence[str], line: int) -> str:
    if not 0 < line <= len(source_lines):
        return ''

    return source_lines[line - 1].strip()


def draft_test_findings(report: CheckReport, workspace: GitWorkspace) -> Iterator[FindingDraft]:
    finding_paths = {finding.path for finding in report.findings}
    source_lines = {
        path: read_source_lines(workspace.root.joinpath(path)) for path in finding_paths
    }
    yield from (
        FindingDraft(
            source='test-idioms',
            path=finding.path,
            line=finding.line,
            rule=finding.rule_id,
            severity=finding.severity,
            message=finding.message,
            matched=strip_source_line(source_lines[finding.path], finding.line),
            write=finding.idiom,
            docs=finding.docs,
        )
        for finding in report.findings
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class ConventionScanner:
    workspace: GitWorkspace
    project: ProjectConfig
    source_checker: SourceIdiomChecker = field(default_factory=SourceIdiomChecker.from_rules)
    conventions: ConventionChoice | None = None

    @property
    def python_scope(self) -> PythonScope:
        return PythonScope(workspace=self.workspace, project=self.project)

    @property
    def runs_plugin_rules(self) -> bool:
        return self.conventions != 'project'

    def check_python_files(self, python_files: Iterable[Path]) -> Iterator[FindingDraft]:
        if not self.runs_plugin_rules:
            return

        for source_path in python_files:
            relative_path = self.workspace.describe_relative(source_path)
            reports = self.source_checker.check_source_path(source_path)
            yield from (draft_source_finding(report, relative_path) for report in reports)

    def check_test_files(self, test_files: Sequence[Path]) -> Iterator[FindingDraft]:
        if not test_files or not self.runs_plugin_rules:
            return

        test_checker = TestIdiomChecker(
            rules=RuleCatalog.bundled().select(self.project),
            loader=SourceLoader(root=self.workspace.root),
        )
        yield from draft_test_findings(test_checker.check(test_files), self.workspace)

    def scan_files(self, python_files: Sequence[Path]) -> FindingsRecord:
        python_scope = self.python_scope
        test_files = list(filter(python_scope.is_test_file, python_files))
        scope = tuple(map(self.workspace.describe_relative, python_files))
        instruction_catalog = InstructionCatalog(root=self.workspace.root)
        head_commit = self.workspace.head_commit
        empty_record = FindingsRecord(
            scope=scope,
            test_paths=frozenset(map(self.workspace.describe_relative, test_files)),
            instruction_files=instruction_catalog.map_governed_paths(scope),
            conventions=self.conventions,
            commit=head_commit,
            uncommitted_renames=find_uncommitted_renames(self.workspace, head_commit),
        )
        drafts = chain(self.check_python_files(python_files), self.check_test_files(test_files))
        return reduce(FindingsRecord.add_draft, drafts, empty_record)
