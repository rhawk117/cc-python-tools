"""Runs both idiom checkers over a scan scope and numbers what they find.

Source files go through the python-idioms catalog and test files, as the project's
scope tells them apart, through the test-harness rules.
Python-idioms findings carry no severity of their own and count as warnings, except a
file that does not parse, which is an error.
"""

from dataclasses import dataclass, field
from functools import reduce
from itertools import chain, filterfalse
from pathlib import Path
from typing import TYPE_CHECKING

from python_idioms.checker import IdiomChecker as SourceIdiomChecker
from test_harness.idioms.catalog import RuleCatalog
from test_harness.idioms.checker import IdiomChecker as TestIdiomChecker
from test_harness.idioms.source import SourceLoader

from worker_orchestration.findings.domain import FindingDraft, FindingsRecord
from worker_orchestration.findings.instructions import InstructionCatalog
from worker_orchestration.workspace.scope import PythonScope

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator, Sequence

    from python_idioms.reports import FindingReport
    from test_harness.config import ProjectConfig
    from test_harness.idioms.checker import CheckReport

    from worker_orchestration.plans.domain import ConventionChoice
    from worker_orchestration.workspace.repository import GitWorkspace


def draft_source_finding(report: FindingReport, relative_path: str) -> FindingDraft:
    severity = 'error' if report.rule == 'syntax-error' else 'warning'
    return FindingDraft(
        source='python-idioms',
        path=relative_path,
        line=report.line,
        rule=report.rule,
        severity=severity,
        message=report.intent,
        matched=report.matched,
        write=report.write,
        docs=report.docs,
    )


def draft_test_findings(report: CheckReport, workspace: GitWorkspace) -> Iterator[FindingDraft]:
    yield from (
        FindingDraft(
            source='test-idioms',
            path=finding.path,
            line=finding.line,
            rule=finding.rule_id,
            severity=finding.severity,
            message=finding.message,
            write=finding.idiom,
        )
        for finding in report.findings
    )
    yield from (
        FindingDraft(
            source='test-idioms',
            path=workspace.describe_relative(Path(path)),
            line=1,
            rule='syntax-error',
            severity='error',
            message='the file does not parse',
        )
        for path in report.unparsable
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

    def check_source_files(self, source_files: Iterable[Path]) -> Iterator[FindingDraft]:
        if not self.runs_plugin_rules:
            return

        for source_path in source_files:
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
        source_files = filterfalse(python_scope.is_test_file, python_files)
        scope = tuple(map(self.workspace.describe_relative, python_files))
        instruction_catalog = InstructionCatalog(root=self.workspace.root)
        empty_record = FindingsRecord(
            scope=scope,
            test_paths=frozenset(map(self.workspace.describe_relative, test_files)),
            instruction_files=instruction_catalog.map_governed_paths(scope),
        )
        drafts = chain(self.check_source_files(source_files), self.check_test_files(test_files))
        return reduce(FindingsRecord.add_draft, drafts, empty_record)
