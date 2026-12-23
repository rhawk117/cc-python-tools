"""The suite-audit commands that turn the picked candidates into an approved plan."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

import msgspec

from worker_orchestration.cli.suite_audit_context import print_lines
from worker_orchestration.core.exception import DependencyCycleError, OrchestrationError
from worker_orchestration.core.upgrade_exception import (
    TriageNotStartedError,
    UnmeasuredModulesError,
    UnplannedRunError,
    UnreadyPlanError,
    WaitingReadersError,
)
from worker_orchestration.schemas.candidate_rules import CandidateRule
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.plans import PlannedWork
from worker_orchestration.schemas.upgrade import UpgradeState
from worker_orchestration.services.findings.selection import FindingSelection
from worker_orchestration.services.plans.graph import SliceGraph
from worker_orchestration.services.plans.policy import PlanPolicy
from worker_orchestration.services.suites.planning import UpgradePlanner
from worker_orchestration.services.suites.progress import UpgradeProgress
from worker_orchestration.services.suites.rules import CandidatePolicy
from worker_orchestration.services.suites.suite_map import collect_modules
from worker_orchestration.stores.state import decode_document

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.cli.suite_audit_context import CommandContext, UpgradeRun
    from worker_orchestration.schemas.findings import Finding
    from worker_orchestration.schemas.plans import ConventionChoice
    from worker_orchestration.services.suites.rules import CandidateProblem


def find_candidate_problems(
    candidates: Sequence[Finding], test_paths: frozenset[str]
) -> list[CandidateProblem]:
    policies = (CandidatePolicy.of(candidate, test_paths) for candidate in candidates)
    return list(filter(None, (policy.get_candidate_problem() for policy in policies)))


def find_triage_problem(state: UpgradeState) -> OrchestrationError | None:
    if state.readers is None:
        return TriageNotStartedError()

    if waiting := state.waiting_readers:
        return WaitingReadersError(numbers=(batch.number for batch in waiting))

    return None


def find_measure_problem(
    context: CommandContext, picked: Sequence[Finding]
) -> OrchestrationError | None:
    measured = context.upgrade_store.load_measures('before.json')
    if isinstance(measured, OrchestrationError):
        return measured

    changed_tests = frozenset(
        item.path for item in picked if CandidateRule(item.rule).shape.on_tests
    )
    modules_by_test = context.suite.create_map().map_modules()
    unmeasured = collect_modules(modules_by_test, changed_tests).difference(measured.modules)
    if unmeasured:
        return UnmeasuredModulesError(modules=unmeasured)

    return None


@dataclass(slots=True, kw_only=True, frozen=True)
class PlanCommand:
    pick: str
    conventions: ConventionChoice

    def pick_candidates(self, run: UpgradeRun) -> Sequence[Finding] | OrchestrationError:
        if problem := find_triage_problem(run.state):
            return problem

        picked = FindingSelection.parse(self.pick).select_findings(run.record)
        if isinstance(picked, OrchestrationError):
            return picked

        problems = find_candidate_problems(picked, run.record.test_paths)
        return next(iter(problems), None) or picked

    def run(self, context: CommandContext) -> ExitCode:
        run = context.load_run()
        if isinstance(run, OrchestrationError):
            return context.refuse(run)

        picked = self.pick_candidates(run)
        if isinstance(picked, OrchestrationError):
            return context.refuse(picked)

        if problem := find_measure_problem(context, picked):
            return context.refuse(problem)

        planner = UpgradePlanner(
            test_placement=context.suite.create_placement(),
            conventions=self.conventions,
        )
        plan = msgspec.structs.replace(
            planner.create_upgrade_plan(picked), check_commands=context.list_check_commands()
        )
        context.findings_store.save_record(run.record.mark_picked(picked))
        plan_path = context.checkout.state_folder.write_document(plan, 'plan.yaml')
        context.upgrade_store.save_state(run.state.record_plan())
        lines = [
            f'{len(picked)} candidate(s) in {len(plan.slices)} slice(s): {plan_path}',
            'next: write every FILL IN, run worker-plan check, show the user, suite-audit approve',
        ]
        print_lines(context.std, lines)
        return ExitCode.CLEAN


def find_plan_issues(plan: PlannedWork) -> list[Exception]:
    waves = SliceGraph(plan=plan).schedule_waves()
    cycle = [waves] if isinstance(waves, DependencyCycleError) else []
    return [*PlanPolicy(plan=plan).get_plan_issues(), *cycle]


@dataclass(slots=True, kw_only=True, frozen=True)
class ApproveCommand:
    lines: int

    def run(self, context: CommandContext) -> ExitCode:
        state = context.upgrade_store.load_state()
        if isinstance(state, OrchestrationError):
            return context.refuse(state)

        if not state.planned:
            return context.refuse(UnplannedRunError())

        plan_path = context.checkout.state_folder.locate_document('plan.yaml')
        plan = decode_document(plan_path, PlannedWork, 'suite-audit plan')
        if isinstance(plan, OrchestrationError):
            return context.refuse(plan)

        if issues := find_plan_issues(plan):
            return context.refuse(UnreadyPlanError(issues=issues))

        context.upgrade_store.save_state(state.record_approval(self.lines))
        context.std.write_line(f'approved: {len(plan.slices)} slice(s), {self.lines} more lines')
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class StatusCommand:
    def run(self, context: CommandContext) -> ExitCode:
        state = context.upgrade_store.load_state()
        record = context.findings_store.load_record()
        progress = UpgradeProgress(
            state=state if isinstance(state, UpgradeState) else None,
            is_scanned=not isinstance(record, OrchestrationError),
        )
        context.std.write_line(progress.render())
        return ExitCode.CLEAN
