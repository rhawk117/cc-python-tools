"""The conventions commands and the context each one runs in.

Each command loads the findings record from the state folder, changes or reads it, and
returns an exit code; none of them parses arguments or touches the real streams. A scan
merges what it finds into the recorded findings, so numbers and verdicts survive it.
"""

from copy import replace
from dataclasses import dataclass
from itertools import chain
from operator import attrgetter
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import msgspec

from worker_orchestration.cli.command_line import emit_report, refuse
from worker_orchestration.core.exception import (
    MissingDocumentError,
    MissingInstructionFileError,
    OrchestrationError,
)
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.findings import FindingDraft, FindingsRecord
from worker_orchestration.services.findings.grouping import SliceLimits
from worker_orchestration.services.findings.merging import RescanMerge
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.findings.planning import FixPlanner
from worker_orchestration.services.findings.report import (
    FindingsReport,
    describe_merge,
    describe_verification,
)
from worker_orchestration.services.findings.scan import ConventionScanner
from worker_orchestration.services.findings.selection import FindingSelection
from worker_orchestration.services.findings.verification import FixVerification

if TYPE_CHECKING:
    from collections.abc import Sequence

    from python_idioms.adapters.console import StandardIO

    from worker_orchestration.cli.command_line import ProjectCheckout
    from worker_orchestration.schemas.domain_types import OutputFormat
    from worker_orchestration.schemas.findings import Severity
    from worker_orchestration.schemas.plans import ConventionChoice
    from worker_orchestration.stores.findings import FindingsStore

type AddedSource = Literal['instructions', 'review']
TOOL_NAME = 'conventions'


def create_empty_record() -> FindingsRecord:
    return FindingsRecord(scope=(), test_paths=frozenset(), instruction_files={})


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    checkout: ProjectCheckout
    findings_store: FindingsStore
    output_format: OutputFormat
    std: StandardIO

    def scanner_for(self, conventions: ConventionChoice | None) -> ConventionScanner:
        return ConventionScanner(
            workspace=self.checkout.workspace,
            project=self.checkout.project,
            conventions=conventions,
        )

    def refuse(self, problem: Exception) -> ExitCode:
        return refuse(TOOL_NAME, self.std, problem)

    def load_record(self) -> FindingsRecord | OrchestrationError:
        return self.findings_store.load_record()

    def save_record(self, record: FindingsRecord) -> None:
        self.findings_store.save_record(record)

    def emit_record(self, record: FindingsRecord) -> ExitCode:
        return emit_report(self.std, self.output_format, FindingsReport(record=record))

    def find_missing_paths(self, record: FindingsRecord) -> frozenset[str]:
        recorded_paths = frozenset(
            chain(
                record.scope,
                record.test_paths,
                record.instruction_files,
                chain.from_iterable(record.instruction_files.values()),
                map(attrgetter('path'), record.findings),
            )
        )
        root = self.checkout.workspace.root
        return frozenset(path for path in recorded_paths if not root.joinpath(path).is_file())

    def read_test_sources(self, paths: Sequence[str]) -> dict[str, str]:
        source_paths = map(self.checkout.workspace.root.joinpath, paths)
        return {
            relative: source_path.read_text('utf-8')
            for relative, source_path in zip(paths, source_paths, strict=True)
            if source_path.is_file()
        }


@dataclass(slots=True, kw_only=True, frozen=True)
class ScanCommand:
    targets: Sequence[Path]
    base: str | None
    conventions: ConventionChoice | None
    fresh: bool

    def load_previous_record(self, context: CommandContext) -> FindingsRecord | OrchestrationError:
        if self.fresh:
            return create_empty_record()

        record = context.load_record()
        if isinstance(record, MissingDocumentError):
            return create_empty_record()

        return record

    def run(self, context: CommandContext) -> ExitCode:
        previous = self.load_previous_record(context)
        if isinstance(previous, OrchestrationError):
            return context.refuse(previous)

        conventions = self.conventions or previous.conventions
        requested = msgspec.structs.replace(create_empty_record(), conventions=conventions)
        rescan_merge = RescanMerge(
            previous=previous, rescanned=requested, missing_paths=frozenset()
        )
        if problem := rescan_merge.get_conventions_problem():
            return context.refuse(problem)

        python_files = context.checkout.python_scope.resolve_scope(self.targets, self.base)
        if isinstance(python_files, OrchestrationError):
            return context.refuse(python_files)

        scanned = context.scanner_for(conventions).scan_files(python_files)
        merged = replace(
            rescan_merge,
            rescanned=msgspec.structs.replace(scanned, conventions=conventions),
            missing_paths=context.find_missing_paths(previous),
        ).merge_records()
        record = merged.record
        context.save_record(record)
        context.emit_record(record)
        if context.output_format == 'markdown':
            context.std.write_line(describe_merge(merged))

        has_open = any(finding.is_open for finding in record.findings)
        if has_open:
            return ExitCode.PROBLEMS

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
            return create_empty_record()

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
    files_per_slice: int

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
                tracked_paths=context.checkout.list_tracked_paths(),
                test_paths=record.test_paths,
            ),
            test_sources=context.read_test_sources(sorted(record.test_paths)),
            limits=SliceLimits(max_files=self.files_per_slice),
        )
        plan = planner.create_fix_plan(picked)
        context.save_record(record.mark_picked(picked))
        plan_path = context.checkout.state_folder.write_document(plan, 'plan.yaml')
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
        picked_files = map(context.checkout.workspace.root.joinpath, picked_paths)
        rescanned = context.scanner_for(record.conventions).scan_files(
            list(filter(Path.is_file, picked_files))
        )
        verification = FixVerification(record=record, rescanned=rescanned)
        verification_report = verification.verify_fixes()
        context.std.write_line(describe_verification(verification_report))
        if verification_report.is_clean:
            return ExitCode.CLEAN

        return ExitCode.PROBLEMS
