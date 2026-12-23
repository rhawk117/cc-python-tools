"""The worker-plan subcommands and the context each of them runs in.

check, start, brief, scope, behavior and definitions act on the plan of one git
repository through the context. project needs no repository, so it takes only the
output streams.
"""

from dataclasses import dataclass
from itertools import chain
from typing import TYPE_CHECKING

from python_agent_tools_core.services.toolchain import (
    UV_LOCK_NAME,
    UV_SETTINGS_NAME,
    UV_TABLE,
    read_toolchain,
)

from worker_orchestration.adapters.repository import GitWorkspace
from worker_orchestration.cli.command_line import open_checkout, refuse
from worker_orchestration.core.exception import (
    DependencyCycleError,
    OrchestrationError,
    UnknownSliceError,
)
from worker_orchestration.schemas.baseline import PlanBaseline
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.plans import PlannedWork, WorkSlice
from worker_orchestration.services.plans.behavior import BehaviorCheck
from worker_orchestration.services.plans.briefs import BriefWriter
from worker_orchestration.services.plans.check_commands import ProjectChecks, describe_project
from worker_orchestration.services.plans.definitions import compare_definitions, survey_definitions
from worker_orchestration.services.plans.graph import SliceGraph
from worker_orchestration.services.plans.policy import PlanPolicy
from worker_orchestration.services.plans.report import (
    describe_behavior,
    describe_definitions,
    describe_issues,
    describe_scope,
    describe_waves,
)
from worker_orchestration.services.plans.scope import measure_scope
from worker_orchestration.stores.state import decode_document

if TYPE_CHECKING:
    from pathlib import Path

    from python_agent_tools_core.services.toolchain import Toolchain
    from python_idioms.adapters.console import StandardIO

    from worker_orchestration.core.interfaces import CommandRunner
    from worker_orchestration.schemas.baseline import DefinitionSurvey
    from worker_orchestration.services.plans.graph import Waves
    from worker_orchestration.services.python_scope import PythonScope
    from worker_orchestration.stores.state import StateFolder


TOOL_NAME = 'worker-plan'


def find_slice(plan: PlannedWork, slice_name: str | None) -> WorkSlice | UnknownSliceError | None:
    if slice_name is None:
        return None

    return plan.find_slice(slice_name) or UnknownSliceError(slice_name=slice_name)


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    workspace: GitWorkspace
    state_folder: StateFolder
    plan_path: Path
    runner: CommandRunner
    std: StandardIO
    plugin_root: Path | None = None

    @property
    def tools_folder(self) -> Path | None:
        if not self.plugin_root:
            return None

        return self.plugin_root.joinpath('bin')

    def refuse(self, problem: Exception) -> ExitCode:
        return refuse(TOOL_NAME, self.std, problem)

    def load_plan(self) -> PlannedWork | OrchestrationError:
        return decode_document(self.plan_path, PlannedWork, 'write the plan')

    def load_baseline(self) -> PlanBaseline | OrchestrationError:
        baseline_path = self.state_folder.locate_document('baseline.json')
        return decode_document(baseline_path, PlanBaseline, 'worker-plan start')

    def open_python_scope(self) -> PythonScope | ExitCode:
        checkout = open_checkout(TOOL_NAME, self.workspace.root, self.std)
        if isinstance(checkout, ExitCode):
            return checkout

        return checkout.python_scope

    def survey_scope(self, python_scope: PythonScope) -> DefinitionSurvey | ExitCode:
        paths = python_scope.resolve_scope((), None)
        if not isinstance(paths, list):
            return self.refuse(paths)

        return survey_definitions(self.workspace.root, paths)

    def schedule_plan(self, plan: PlannedWork) -> Waves | None:
        issues = PlanPolicy(plan=plan).get_plan_issues()
        waves = SliceGraph(plan=plan).schedule_waves()
        if isinstance(waves, DependencyCycleError):
            self.std.write_line(describe_issues(chain(issues, [waves])))
            return None

        if issues:
            self.std.write_line(describe_issues(issues))
            return None

        return waves


@dataclass(slots=True, kw_only=True, frozen=True)
class CheckCommand:
    def run(self, context: CommandContext) -> ExitCode:
        plan = context.load_plan()
        if isinstance(plan, OrchestrationError):
            return context.refuse(plan)

        for warning in PlanPolicy(plan=plan).get_plan_warnings():
            context.std.write_line(f'warning: {warning}')

        if (waves := context.schedule_plan(plan)) is None:
            return ExitCode.PROBLEMS

        context.std.write_line(describe_waves(waves))
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class StartCommand:
    def run(self, context: CommandContext) -> ExitCode:
        plan = context.load_plan()
        if isinstance(plan, OrchestrationError):
            return context.refuse(plan)

        if (waves := context.schedule_plan(plan)) is None:
            return ExitCode.PROBLEMS

        python_scope = context.open_python_scope()
        if isinstance(python_scope, ExitCode):
            return python_scope

        for command in plan.behavior_commands:
            context.std.write_line(f'behavior command: {command}')

        outputs = BehaviorCheck(runner=context.runner).record_outputs(plan.behavior_commands)
        if isinstance(outputs, OrchestrationError):
            return context.refuse(outputs)

        survey = context.survey_scope(python_scope)
        if isinstance(survey, ExitCode):
            return survey

        tree = context.workspace.take_snapshot()
        baseline = PlanBaseline(tree=tree, survey=survey, outputs=outputs)
        baseline_path = context.state_folder.write_document(baseline, 'baseline.json')
        context.std.write_line(describe_waves(waves))
        context.std.write_line(f'\nbaseline: {baseline_path}')
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class BriefCommand:
    slice_name: str

    def run(self, context: CommandContext) -> ExitCode:
        plan = context.load_plan()
        if isinstance(plan, OrchestrationError):
            return context.refuse(plan)

        work_slice = find_slice(plan, self.slice_name)
        if not isinstance(work_slice, WorkSlice):
            return context.refuse(UnknownSliceError(slice_name=self.slice_name))

        brief_writer = BriefWriter(plan=plan, tools_folder=context.tools_folder)
        context.std.write_line(brief_writer.render_brief(work_slice))
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class ScopeCommand:
    slice_name: str | None

    def run(self, context: CommandContext) -> ExitCode:
        plan = context.load_plan()
        if isinstance(plan, OrchestrationError):
            return context.refuse(plan)

        baseline = context.load_baseline()
        if isinstance(baseline, OrchestrationError):
            return context.refuse(baseline)

        work_slice = find_slice(plan, self.slice_name)
        if isinstance(work_slice, UnknownSliceError):
            return context.refuse(work_slice)

        changed_paths = context.workspace.find_changes_since(baseline.tree)
        if isinstance(changed_paths, OrchestrationError):
            return context.refuse(changed_paths)

        scope_report = measure_scope(plan, set(changed_paths), work_slice)
        context.std.write_line(describe_scope(scope_report))
        return ExitCode.PROBLEMS if scope_report.strayed else ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class BehaviorCommand:
    def run(self, context: CommandContext) -> ExitCode:
        plan = context.load_plan()
        if isinstance(plan, OrchestrationError):
            return context.refuse(plan)

        if not plan.behavior_commands:
            context.std.write_line('the plan has no behavior commands')
            return ExitCode.CLEAN

        baseline = context.load_baseline()
        if isinstance(baseline, OrchestrationError):
            return context.refuse(baseline)

        differences = BehaviorCheck(runner=context.runner).find_differences(
            plan.behavior_commands, baseline.outputs
        )
        if isinstance(differences, OrchestrationError):
            return context.refuse(differences)

        context.std.write_line(describe_behavior(plan.behavior_commands, differences))
        return ExitCode.PROBLEMS if differences else ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class DefinitionsCommand:
    def run(self, context: CommandContext) -> ExitCode:
        baseline = context.load_baseline()
        if isinstance(baseline, OrchestrationError):
            return context.refuse(baseline)

        python_scope = context.open_python_scope()
        if isinstance(python_scope, ExitCode):
            return python_scope

        survey = context.survey_scope(python_scope)
        if isinstance(survey, ExitCode):
            return survey

        definition_report = compare_definitions(baseline.survey, survey)
        context.std.write_line(describe_definitions(definition_report))
        return ExitCode.CLEAN if definition_report.only_moved else ExitCode.PROBLEMS


def find_uv_project(start: Path, last: Path | None) -> tuple[Path, Toolchain] | None:
    folders = (start, *start.parents)
    if last in folders:
        folders = folders[: folders.index(last) + 1]

    if locked := next((f for f in folders if f.joinpath(UV_LOCK_NAME).is_file()), None):
        return locked, read_toolchain(locked)

    candidates = ((folder, read_toolchain(folder)) for folder in folders)
    return next((found for found in candidates if found[1].uv), None)


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectCommand:
    root: Path

    def run(self, std: StandardIO) -> ExitCode:
        workspace = GitWorkspace.discover(self.root)
        repository_root = workspace.root if isinstance(workspace, GitWorkspace) else None
        answer = 'yes' if repository_root else 'no'
        std.write_line(f'git repository: {answer}')
        found = find_uv_project(self.root, repository_root)
        if found is None:
            std.write_error(
                f'{TOOL_NAME}: only uv projects are supported: {self.root} has no '
                f'{UV_LOCK_NAME}, {UV_SETTINGS_NAME} or [tool.{UV_TABLE}] table; '
                'run `uv lock` there to create uv.lock'
            )
            return ExitCode.CANNOT_RUN

        folder, toolchain = found
        std.write_line(f'project folder: {folder} (run the check commands there)')
        std.write_line(describe_project(ProjectChecks(toolchain=toolchain)))
        return ExitCode.CLEAN
