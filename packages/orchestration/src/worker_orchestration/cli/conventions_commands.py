"""The conventions commands and the context each one runs in.

Each command loads the findings record from the state folder, changes or reads it, and
returns an exit code; none of them parses arguments or touches the real streams. A scan
merges what it finds into the recorded findings, so numbers and verdicts survive it.
Verify and close record findings as fixed.
"""

from dataclasses import dataclass
from operator import attrgetter
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import msgspec

from worker_orchestration.cli.conventions_context import create_empty_record
from worker_orchestration.core.exception import (
    MissingDocumentError,
    MissingInstructionFileError,
    OrchestrationError,
)
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.findings.grouping import SliceLimits
from worker_orchestration.services.findings.merging import RescanMerge, get_conventions_problem
from worker_orchestration.services.findings.module_location import ModuleLocator
from worker_orchestration.services.findings.planning import FixPlanner
from worker_orchestration.services.findings.report import (
    describe_merge,
    describe_verification,
)
from worker_orchestration.services.findings.selection import FindingSelection
from worker_orchestration.services.findings.verification import FixVerification

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.cli.conventions_context import CommandContext
    from worker_orchestration.schemas.findings import FindingsRecord, Severity
    from worker_orchestration.schemas.plans import ConventionChoice

type AddedSource = Literal['instructions', 'review']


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

        if problem := get_conventions_problem(
            recorded=previous.conventions, requested=self.conventions
        ):
            return context.refuse(problem)

        python_files = context.checkout.python_scope.resolve_scope(self.targets, self.base)
        if isinstance(python_files, OrchestrationError):
            return context.refuse(python_files)

        conventions = self.conventions or previous.conventions
        rescan_merge = RescanMerge(
            previous=previous,
            rescanned=context.scanner_for(conventions).scan_files(python_files),
            missing_paths=context.find_missing_paths(previous),
        )
        merged = rescan_merge.merge_records()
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
class CloseCommand:
    numbers: Sequence[int]

    def run(self, context: CommandContext) -> ExitCode:
        record = context.load_record()
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        if problem := record.get_unknown_numbers_problem(self.numbers):
            return context.refuse(problem)

        context.save_record(record.mark_fixed(self.numbers))
        context.std.write_line(f'closed {len(set(self.numbers))} finding(s)')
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

        test_paths = record.test_paths | context.select_test_paths(picked)
        planner = FixPlanner(
            record=msgspec.structs.replace(record, test_paths=test_paths),
            module_locator=ModuleLocator(
                tracked_paths=context.checkout.list_tracked_paths(),
                test_paths=test_paths,
            ),
            test_sources=context.read_test_sources(sorted(test_paths)),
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
        fixed_numbers = map(attrgetter('number'), verification_report.fixed)
        context.save_record(record.mark_fixed(fixed_numbers))
        context.std.write_line(describe_verification(verification_report))
        if verification_report.is_clean:
            return ExitCode.CLEAN

        return ExitCode.PROBLEMS
