"""The suite-audit commands that plant faults: before the upgrade, and after it to compare.

Both are slow, because they run pytest once per fault. Measuring saves
every module as it finishes, so a stopped run continues where it was. The audit record is
read again after the last module, because candidates are added while a measurement runs.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from test_harness.adapters.repository import GitRepository
from test_harness.core.exception import CarryChangesError, WorktreeCreationError
from test_harness.services.value.report import CampaignReport

from worker_orchestration.core.exception import OrchestrationError
from worker_orchestration.core.upgrade_exception import UnapprovedPlanError
from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.plans import PlannedWork
from worker_orchestration.schemas.upgrade import MeasuredSuite, ModuleMeasure, SuiteWeight
from worker_orchestration.services.suites.audit import SuiteCoverage
from worker_orchestration.services.suites.comparison import SuiteAfter, SuiteComparison
from worker_orchestration.services.suites.measurement import ModuleMeasurer, describe_measure
from worker_orchestration.services.suites.regressions import map_digests
from worker_orchestration.services.suites.suite_map import collect_modules, list_importers
from worker_orchestration.stores.state import decode_document

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence
    from pathlib import Path

    from worker_orchestration.cli.suite_audit_context import CommandContext
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.upgrade import UpgradeState


@dataclass(slots=True, kw_only=True, frozen=True)
class MeasureJob:
    module: str
    tests: Sequence[str]
    max_mutants: int


def describe_untested(job: MeasureJob) -> ModuleMeasure:
    return ModuleMeasure(
        tests=(),
        max_mutants=job.max_mutants,
        summary=CampaignReport(results=(), tests=frozenset()).summarize(),
        complete=False,
        problem='no test file imports it',
    )


def iter_measures(
    context: CommandContext, jobs: Sequence[MeasureJob]
) -> Iterator[tuple[str, ModuleMeasure]]:
    yield from ((job.module, describe_untested(job)) for job in jobs if not job.tests)
    tested_jobs = [job for job in jobs if job.tests]
    if not tested_jobs:
        return

    repository = GitRepository(repository=context.checkout.workspace.repository)
    with repository.scratch_worktree(carry_working_changes=True) as worktree:
        for job in tested_jobs:
            measurer = ModuleMeasurer(
                root=worktree.mirror(context.root),
                project_folder=worktree.mirror(context.project_folder),
                settings=context.checkout.project.mutation,
                max_mutants=job.max_mutants,
            )
            measure = measurer.measure_module(job.module, job.tests)
            context.std.write_error(describe_measure(job.module, measure))
            yield job.module, measure


@dataclass(slots=True, kw_only=True, frozen=True)
class MeasureCommand:
    modules: Sequence[Path]
    every_module: bool
    max_mutants: int

    def choose_modules(
        self, record: FindingsRecord, modules_by_test: dict[str, frozenset[str]]
    ) -> frozenset[str]:
        if self.modules:
            return frozenset(module.as_posix() for module in self.modules)

        if self.every_module:
            return collect_modules(modules_by_test, record.test_paths)

        flagged = {
            finding.path
            for finding in record.findings
            if finding.is_open and finding.rule != CandidateRule.DEAD_WEIGHT
        }
        return collect_modules(modules_by_test, flagged)

    def refresh_record(
        self, context: CommandContext, coverage: SuiteCoverage
    ) -> FindingsRecord | OrchestrationError:
        run = context.load_run()
        if isinstance(run, OrchestrationError):
            return run

        auditor = context.create_auditor(run.state)
        record = auditor.refresh_dead_weight(run.record, coverage)
        context.findings_store.save_record(record)
        return record

    def run(self, context: CommandContext) -> ExitCode:
        run = context.load_run()
        measured = context.upgrade_store.load_measures('before.json')
        if isinstance(run, OrchestrationError):
            return context.refuse(run)

        if isinstance(measured, OrchestrationError):
            return context.refuse(measured)

        modules_by_test = context.suite.create_map().map_modules()
        jobs = [
            MeasureJob(
                module=module,
                tests=list_importers(modules_by_test, module),
                max_mutants=self.max_mutants,
            )
            for module in sorted(self.choose_modules(run.record, modules_by_test))
            if measured.needs_measure(module, self.max_mutants)
        ]
        context.std.write_error(f'{len(jobs)} module(s) to measure')
        try:
            for module, measure in iter_measures(context, jobs):
                measured = measured.add_module(module, measure)
                context.upgrade_store.save_measures(measured, 'before.json')
        except (CarryChangesError, WorktreeCreationError) as problem:
            return context.refuse(problem)

        folder = context.checkout.workspace.describe_relative(context.project_folder)
        coverage = SuiteCoverage(
            measured=measured, modules_by_test=modules_by_test, project_folder=folder
        )
        record = self.refresh_record(context, coverage)
        if isinstance(record, OrchestrationError):
            return context.refuse(record)

        dead = [
            finding
            for finding in record.findings
            if finding.is_open and finding.rule == CandidateRule.DEAD_WEIGHT
        ]
        context.std.write_line(
            f'{len(measured.modules)} module(s) measured, {len(dead)} dead test(s); '
            'suite-audit report lists them'
        )
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class CompareCommand:
    def list_jobs(
        self, context: CommandContext, plan: PlannedWork, before: MeasuredSuite
    ) -> list[MeasureJob]:
        modules_by_test = context.suite.create_map().map_modules()
        jobs = (
            MeasureJob(
                module=module,
                tests=list_importers(modules_by_test, module),
                max_mutants=measure.max_mutants,
            )
            for module, measure in before.modules.items()
        )
        return [
            job
            for job in jobs
            if not plan.planned_files.isdisjoint((
                *job.tests,
                *before.modules[job.module].tests,
            ))
        ]

    def measure_after(
        self, context: CommandContext, state: UpgradeState, before: MeasuredSuite
    ) -> SuiteComparison | Exception:
        plan_path = context.checkout.state_folder.locate_document('plan.yaml')
        plan = decode_document(plan_path, PlannedWork, 'suite-audit plan')
        if isinstance(plan, OrchestrationError):
            return plan

        suite = context.suite_runner.run_suite()
        if isinstance(suite, OrchestrationError):
            return suite

        jobs = [] if suite.failed else self.list_jobs(context, plan, before)
        try:
            measured = MeasuredSuite(modules=dict(iter_measures(context, jobs)))
        except (CarryChangesError, WorktreeCreationError) as problem:
            return problem

        context.upgrade_store.save_measures(measured, 'after.json')
        after = SuiteAfter(
            run=suite,
            weight=SuiteWeight(lines=context.suite.count_lines(), seconds=suite.seconds),
            digests=map_digests(context.suite.surveys),
            measured=measured,
        )
        return SuiteComparison(state=state, before=before, after=after)

    def run(self, context: CommandContext) -> ExitCode:
        state = context.upgrade_store.load_state()
        before = context.upgrade_store.load_measures('before.json')
        if isinstance(state, OrchestrationError):
            return context.refuse(state)

        if isinstance(before, OrchestrationError):
            return context.refuse(before)

        if not state.approved:
            return context.refuse(UnapprovedPlanError())

        comparison = self.measure_after(context, state, before)
        if isinstance(comparison, Exception):
            return context.refuse(comparison)

        is_clean = not comparison.list_problems()
        context.upgrade_store.save_state(state.record_comparison(clean=is_clean))
        context.std.write_line(comparison.render_markdown())
        return ExitCode.CLEAN if is_clean else ExitCode.PROBLEMS
