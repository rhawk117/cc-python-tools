"""The conventions commands and the context each one runs in.

Each command loads the findings record from the state folder, changes or reads it, and
returns an exit code; none of them parses arguments or touches the real streams.
"""

from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

import msgspec

from worker_orchestration.errors import MissingDocumentError, OrchestrationError
from worker_orchestration.findings.domain import FindingDraft, FindingsRecord
from worker_orchestration.findings.planning import FixPlanner, ModuleLocator
from worker_orchestration.findings.report import FindingsReport, describe_verification
from worker_orchestration.findings.scan import ConventionScanner
from worker_orchestration.findings.selection import FindingSelection
from worker_orchestration.findings.verification import FixVerification
from worker_orchestration.workspace.scope import PythonScope

if TYPE_CHECKING:
    from collections.abc import Sequence

    from test_harness.config import ProjectConfig
    from test_harness.console import StandardIO

    from worker_orchestration.findings.domain import Severity
    from worker_orchestration.findings.store import FindingsStore
    from worker_orchestration.plans.domain import ConventionChoice
    from worker_orchestration.workspace.repository import GitWorkspace
    from worker_orchestration.workspace.state import StateFolder

type OutputFormat = Literal['markdown', 'json']
type AddedSource = Literal['instructions', 'review']


class ExitCode(IntEnum):
    CLEAN = 0
    FINDINGS = 1
    CANNOT_RUN = 2


class MissingInstructionFileError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('--instruction-file is required when --source is instructions')


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    workspace: GitWorkspace
    state_folder: StateFolder
    findings_store: FindingsStore
    project: ProjectConfig
    output_format: OutputFormat
    std: StandardIO

    def scanner_for(self, conventions: ConventionChoice | None) -> ConventionScanner:
        return ConventionScanner(
            workspace=self.workspace, project=self.project, conventions=conventions
        )

    @property
    def python_scope(self) -> PythonScope:
        return PythonScope(workspace=self.workspace, project=self.project)

    def refuse(self, problem: Exception) -> ExitCode:
        self.std.write_error(f'conventions: {problem}')
        return ExitCode.CANNOT_RUN

    def load_record(self) -> FindingsRecord | OrchestrationError:
        return self.findings_store.load_record()

    def save_record(self, record: FindingsRecord) -> None:
        self.findings_store.save_record(record)

    def emit_record(self, record: FindingsRecord) -> ExitCode:
        if self.output_format == 'json':
            self.std.write_line(msgspec.json.encode(record).decode())
            return ExitCode.CLEAN

        self.std.write_line(FindingsReport(record=record).render_markdown())
        return ExitCode.CLEAN

    def read_test_sources(self, paths: Sequence[str]) -> dict[str, str]:
        source_paths = map(self.workspace.root.joinpath, paths)
        return {
            relative: source_path.read_text('utf-8')
            for relative, source_path in zip(paths, source_paths, strict=True)
            if source_path.is_file()
        }


@runtime_checkable
class Command(Protocol):
    def run(self, context: CommandContext) -> ExitCode: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class ScanCommand:
    targets: Sequence[Path]
    base: str | None
    conventions: ConventionChoice | None

    def run(self, context: CommandContext) -> ExitCode:
        python_files = context.python_scope.resolve_scope(self.targets, self.base)
        if isinstance(python_files, OrchestrationError):
            return context.refuse(python_files)

        scanned = context.scanner_for(self.conventions).scan_files(python_files)
        record = msgspec.structs.replace(scanned, conventions=self.conventions)
        context.save_record(record)
        context.emit_record(record)
        has_open = any(finding.is_open for finding in record.findings)
        if has_open:
            return ExitCode.FINDINGS

        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class AddCommand:
    path: Path
    line: int
    rule: str
    message: str
    instruction_file: str
    severity: Severity
    write: str
    source: AddedSource
    evidence: str

    def load_target_record(self, context: CommandContext) -> FindingsRecord | OrchestrationError:
        record = context.load_record()
        if self.source == 'review' and isinstance(record, MissingDocumentError):
            return FindingsRecord(scope=(), test_paths=frozenset(), instruction_files={})

        return record

    def run(self, context: CommandContext) -> ExitCode:
        if self.source == 'instructions' and not self.instruction_file:
            return context.refuse(MissingInstructionFileError())

        record = self.load_target_record(context)
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        draft = FindingDraft(
            source=self.source,
            matched=self.evidence,
            path=self.path.as_posix(),
            line=self.line,
            rule=self.rule,
            severity=self.severity,
            message=self.message,
            write=self.write,
            docs=self.instruction_file,
        )
        updated_record = record.add_draft(draft)
        context.save_record(updated_record)
        context.std.write_line(f'added finding {max(updated_record.numbers)}')
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class LeaveCommand:
    numbers: Sequence[int]
    reason: str

    def run(self, context: CommandContext) -> ExitCode:
        record = context.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        if problem := record.get_unknown_numbers_problem(self.numbers):
            return context.refuse(problem)

        context.save_record(record.set_aside(self.numbers, self.reason))
        listed = ', '.join(map(str, sorted(self.numbers)))
        context.std.write_line(f'set aside: {listed}')
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class ReportCommand:
    def run(self, context: CommandContext) -> ExitCode:
        record = context.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        return context.emit_record(record)


@dataclass(slots=True, kw_only=True, frozen=True)
class PlanCommand:
    pick: str

    def run(self, context: CommandContext) -> ExitCode:
        record = context.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        picked = FindingSelection.parse(self.pick).select_findings(record)
        if isinstance(picked, OrchestrationError):
            return context.refuse(picked)

        planner = FixPlanner(
            record=record,
            module_locator=ModuleLocator(
                tracked_paths=context.workspace.list_tracked_paths(),
                test_paths=record.test_paths,
            ),
            test_sources=context.read_test_sources(sorted(record.test_paths)),
        )
        plan = planner.create_fix_plan(picked)
        context.save_record(record.mark_picked(picked))
        plan_path = context.state_folder.write_document(plan, 'plan.yaml')
        slice_count = len(plan.slices)
        context.std.write_line(f'{len(picked)} finding(s) in {slice_count} slice(s)')
        context.std.write_line(f'plan: {plan_path}')
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class VerifyCommand:
    def run(self, context: CommandContext) -> ExitCode:
        record = context.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        picked_paths = sorted({finding.path for finding in record.picked_findings})
        picked_files = map(context.workspace.root.joinpath, picked_paths)
        rescanned = context.scanner_for(record.conventions).scan_files(
            list(filter(Path.is_file, picked_files))
        )
        verification = FixVerification(record=record, rescanned=rescanned)
        verification_report = verification.verify_fixes()
        context.std.write_line(describe_verification(verification_report))
        if verification_report.is_clean:
            return ExitCode.CLEAN

        return ExitCode.FINDINGS
