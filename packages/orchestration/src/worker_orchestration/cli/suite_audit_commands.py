"""The suite-audit commands and the context each one runs in.

Each command loads the audit record from the state folder, changes or reads it, and
returns an exit code; none of them parses arguments or touches the real streams.
"""

from dataclasses import dataclass
from enum import IntEnum
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

import msgspec
from test_harness.value.report import CampaignSummary

from worker_orchestration.errors import OrchestrationError
from worker_orchestration.findings.domain import FindingDraft
from worker_orchestration.findings.planning import ModuleLocator
from worker_orchestration.findings.report import FindingsReport
from worker_orchestration.findings.selection import FindingSelection
from worker_orchestration.suites.audit import SuiteAuditor
from worker_orchestration.suites.planning import PropertyPlacement, UpgradePlanner
from worker_orchestration.suites.rules import CandidatePolicy
from worker_orchestration.workspace.scope import PythonScope
from worker_orchestration.workspace.state import decode_document

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from test_harness.config import ProjectConfig
    from test_harness.console import StandardIO

    from worker_orchestration.findings.domain import Finding, FindingsRecord
    from worker_orchestration.findings.store import FindingsStore
    from worker_orchestration.suites.rules import CandidateProblem
    from worker_orchestration.workspace.repository import GitWorkspace
    from worker_orchestration.workspace.state import StateFolder

type OutputFormat = Literal['markdown', 'json']
REPORT_TITLE = 'Test suite candidates'
WORTH_PRODUCER = 'test-harness mutants --format json > FILE'


class ExitCode(IntEnum):
    CLEAN = 0
    CANDIDATES = 1
    CANNOT_RUN = 2


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    workspace: GitWorkspace
    state_folder: StateFolder
    findings_store: FindingsStore
    project: ProjectConfig
    output_format: OutputFormat
    std: StandardIO

    @property
    def python_scope(self) -> PythonScope:
        return PythonScope(workspace=self.workspace, project=self.project)

    @property
    def auditor(self) -> SuiteAuditor:
        return SuiteAuditor(workspace=self.workspace, python_scope=self.python_scope)

    def refuse(self, problem: Exception) -> ExitCode:
        self.std.write_error(f'suite-audit: {problem}')
        return ExitCode.CANNOT_RUN

    def emit_record(self, record: FindingsRecord) -> ExitCode:
        if self.output_format == 'json':
            self.std.write_line(msgspec.json.encode(record).decode())
            return ExitCode.CLEAN

        report = FindingsReport(record=record, title=REPORT_TITLE)
        self.std.write_line(report.render_markdown())
        return ExitCode.CLEAN

    def save_and_emit(self, record: FindingsRecord) -> ExitCode:
        self.findings_store.save_record(record)
        self.emit_record(record)
        has_open = any(finding.is_open for finding in record.findings)
        if has_open:
            return ExitCode.CANDIDATES

        return ExitCode.CLEAN

    def create_placement(self, record: FindingsRecord) -> PropertyPlacement:
        test_paths = sorted(record.test_paths)
        test_files = map(self.workspace.root.joinpath, test_paths)
        return PropertyPlacement(
            test_paths=record.test_paths,
            module_locator=ModuleLocator(
                tracked_paths=self.workspace.list_tracked_paths(),
                test_paths=record.test_paths,
            ),
            test_sources={
                relative: test_file.read_text('utf-8')
                for relative, test_file in zip(test_paths, test_files, strict=True)
                if test_file.is_file()
            },
        )


def find_candidate_problems(
    candidates: Sequence[Finding], test_paths: frozenset[str]
) -> list[CandidateProblem]:
    policies = (CandidatePolicy.of(candidate, test_paths) for candidate in candidates)
    return list(filter(None, (policy.get_candidate_problem() for policy in policies)))


@runtime_checkable
class Command(Protocol):
    def run(self, context: CommandContext) -> ExitCode: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class ScanCommand:
    targets: Sequence[Path]
    base: str | None

    def run(self, context: CommandContext) -> ExitCode:
        python_files = context.python_scope.resolve_scope(self.targets, self.base)
        if isinstance(python_files, OrchestrationError):
            return context.refuse(python_files)

        return context.save_and_emit(context.auditor.scan_files(python_files))


@dataclass(slots=True, kw_only=True, frozen=True)
class WorthCommand:
    reports: Sequence[Path]

    def run(self, context: CommandContext) -> ExitCode:
        record = context.findings_store.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        worth_reports = [
            decode_document(path, CampaignSummary, WORTH_PRODUCER) for path in self.reports
        ]
        if problem := next(
            (item for item in worth_reports if isinstance(item, OrchestrationError)), None
        ):
            return context.refuse(problem)

        decoded = [item for item in worth_reports if isinstance(item, CampaignSummary)]
        return context.save_and_emit(context.auditor.add_worth(record, decoded))


@dataclass(slots=True, kw_only=True, frozen=True)
class AddCommand:
    path: Path
    line: int
    rule: str
    message: str
    subjects: Sequence[str]

    def run(self, context: CommandContext) -> ExitCode:
        record = context.findings_store.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        draft = FindingDraft(
            source='suite-audit',
            path=self.path.as_posix(),
            line=self.line,
            rule=self.rule,
            severity='warning',
            message=self.message,
            subjects=tuple(self.subjects),
        )
        policy = CandidatePolicy.of(draft, record.test_paths)
        if problem := policy.get_candidate_problem():
            return context.refuse(problem)

        updated_record = record.add_draft(draft)
        context.findings_store.save_record(updated_record)
        context.std.write_line(f'added candidate {max(updated_record.numbers)}')
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class LeaveCommand:
    numbers: Sequence[int]
    reason: str

    def run(self, context: CommandContext) -> ExitCode:
        record = context.findings_store.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        if problem := record.get_unknown_numbers_problem(self.numbers):
            return context.refuse(problem)

        context.findings_store.save_record(record.set_aside(self.numbers, self.reason))
        context.std.write_line(f'set aside: {", ".join(map(str, sorted(self.numbers)))}')
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class ReportCommand:
    def run(self, context: CommandContext) -> ExitCode:
        record = context.findings_store.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        return context.emit_record(record)


@dataclass(slots=True, kw_only=True, frozen=True)
class PlanCommand:
    pick: str

    def run(self, context: CommandContext) -> ExitCode:
        record = context.findings_store.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        picked = FindingSelection.parse(self.pick).select_findings(record)
        if isinstance(picked, OrchestrationError):
            return context.refuse(picked)

        if problems := find_candidate_problems(picked, record.test_paths):
            context.std.write_error('\n'.join(map(str, problems)))
            return ExitCode.CANNOT_RUN

        planner = UpgradePlanner(test_placement=context.create_placement(record))
        plan = planner.create_upgrade_plan(picked)
        context.findings_store.save_record(record.mark_picked(picked))
        plan_path = context.state_folder.write_document(plan, 'plan.yaml')
        slice_count = len(plan.slices)
        context.std.write_line(f'{len(picked)} candidate(s) in {slice_count} slice(s)')
        context.std.write_line(f'plan: {plan_path}')
        return ExitCode.CLEAN
