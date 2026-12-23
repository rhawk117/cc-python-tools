"""The suite-audit commands that find candidates and settle what holds.

Each command loads the run from the state folder, changes or reads it, and returns an exit
code; none of them parses arguments or touches the real streams.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from worker_orchestration.cli.suite_audit_context import print_lines
from worker_orchestration.core.exception import OrchestrationError
from worker_orchestration.core.upgrade_exception import (
    LockedTestError,
    RunInProgressError,
    TriageNotStartedError,
    UnknownReaderError,
    UnknownSubjectError,
    UnreadableFileError,
)
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.findings import FindingDraft
from worker_orchestration.services.suites.examples import SuiteModuleSurvey
from worker_orchestration.services.suites.measurement import describe_missed
from worker_orchestration.services.suites.regressions import name_locked
from worker_orchestration.services.suites.rules import CandidatePolicy
from worker_orchestration.services.suites.subjects import map_subject_lines, map_test_lines
from worker_orchestration.services.suites.triage import (
    TriageOptions,
    batch_files,
    describe_unread,
    render_question,
)
from worker_orchestration.services.suites.worth import NamedTest

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from worker_orchestration.cli.suite_audit_context import CommandContext, UpgradeRun
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.upgrade import ReaderBatch, UpgradeState


@dataclass(slots=True, kw_only=True, frozen=True)
class ScanCommand:
    targets: Sequence[Path]
    base: str | None

    def run(self, context: CommandContext) -> ExitCode:
        state = context.upgrade_store.load_state()
        if isinstance(state, OrchestrationError):
            return context.refuse(state)

        if state.readers is not None:
            return context.refuse(RunInProgressError())

        targets = self.targets or [context.project_folder]
        python_files = context.checkout.python_scope.resolve_scope(targets, self.base)
        if isinstance(python_files, OrchestrationError):
            return context.refuse(python_files)

        record = context.create_auditor(state).scan_files(python_files)
        context.findings_store.save_record(record)
        return context.emit_record(record)


def batch_scope(context: CommandContext, record: FindingsRecord) -> list[ReaderBatch]:
    surveys = (
        SuiteModuleSurvey.read(context.root.joinpath(path), path)
        for path in record.scope
        if context.root.joinpath(path).is_file()
    )
    unread = (
        describe_unread(survey, 'tests' if survey.relative_path in record.test_paths else 'source')
        for survey in surveys
        if survey is not None
    )
    return batch_files(filter(None, unread), TriageOptions())


@dataclass(slots=True, kw_only=True, frozen=True)
class TriageCommand:
    def start_triage(self, context: CommandContext, run: UpgradeRun) -> UpgradeState:
        batches = batch_scope(context, run.record)
        context.upgrade_store.save_questions({
            batch.number: render_question(batch, run.record) for batch in batches
        })
        state = run.state.record_readers(batches)
        context.upgrade_store.save_state(state)
        return state

    def run(self, context: CommandContext) -> ExitCode:
        run = context.load_run()
        if isinstance(run, OrchestrationError):
            return context.refuse(run)

        state = self.start_triage(context, run) if run.state.readers is None else run.state
        waiting = state.waiting_readers
        if not waiting:
            context.std.write_line('Every reader has answered.')
            return ExitCode.CLEAN

        lines = [f'{len(waiting)} of {len(state.reader_numbers)} readers left to send.', '']
        lines.extend(
            f'{batch.number}. {batch.kind}, {len(batch.paths)} file(s): '
            f'{context.upgrade_store.locate_question(batch.number)}'
            for batch in waiting
        )
        print_lines(context.std, lines)
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class AnsweredCommand:
    readers: Sequence[int]

    def run(self, context: CommandContext) -> ExitCode:
        state = context.upgrade_store.load_state()
        if isinstance(state, OrchestrationError):
            return context.refuse(state)

        if state.readers is None:
            return context.refuse(TriageNotStartedError())

        answered = frozenset(self.readers)
        if unknown := answered.difference(state.reader_numbers):
            return context.refuse(UnknownReaderError(numbers=unknown))

        updated_state = state.record_answers(answered)
        context.upgrade_store.save_state(updated_state)
        waiting = updated_state.waiting_readers
        context.std.write_line(f'{len(waiting)} reader(s) left')
        return ExitCode.CLEAN


def resolve_subject(subject: str, lines: Mapping[str, int]) -> str | None:
    if subject in lines:
        return subject

    matches = [name for name in lines if name.endswith(f'::{subject}')]
    if len(matches) != 1:
        return None

    [match] = matches
    return match


@dataclass(slots=True, kw_only=True, frozen=True)
class AddCommand:
    path: Path
    rule: str
    message: str
    subjects: Sequence[str]

    def create_draft(self, context: CommandContext, run: UpgradeRun) -> FindingDraft | Exception:
        path = self.path.as_posix()
        source_file = context.root.joinpath(path)
        survey = SuiteModuleSurvey.read(source_file, path) if source_file.is_file() else None
        if survey is None:
            return UnreadableFileError(path=path)

        is_test = path in run.record.test_paths
        lines = map_test_lines(survey) if is_test else map_subject_lines(survey)
        resolved = {subject: resolve_subject(subject, lines) for subject in self.subjects}
        if unknown := [subject for subject, name in resolved.items() if name is None]:
            return UnknownSubjectError(path=path, names=unknown, known=lines)

        subjects = tuple(filter(None, resolved.values()))
        named = frozenset(NamedTest(path=path, name=name) for name in subjects)
        if locked := named.intersection(name_locked(run.state.locked)):
            return LockedTestError(path=path, names=(test.name for test in locked))

        return FindingDraft(
            source='suite-audit',
            path=path,
            line=min(lines[name] for name in subjects),
            rule=self.rule,
            severity='warning',
            message=self.message,
            subjects=subjects,
        )

    def run(self, context: CommandContext) -> ExitCode:
        run = context.load_run()
        if isinstance(run, OrchestrationError):
            return context.refuse(run)

        draft = self.create_draft(context, run)
        if isinstance(draft, Exception):
            return context.refuse(draft)

        policy = CandidatePolicy.of(draft, run.record.test_paths)
        if problem := policy.get_candidate_problem():
            return context.refuse(problem)

        updated_record = run.record.add_draft(draft)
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
        measured = context.upgrade_store.load_measures('before.json')
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        if isinstance(measured, OrchestrationError):
            return context.refuse(measured)

        exit_code = context.emit_record(record)
        missed = describe_missed(measured)
        if missed and context.output_format == 'markdown':
            print_lines(context.std, ['## Faults no test catches', '', *missed])

        return exit_code
