"""Command line for worker-plan: check a work plan, start it, brief workers, check scope.

check     validate the plan and print the waves it runs in
start     check the plan, record the working tree as the baseline, print the waves
brief     print one slice's brief, ready to hand to its worker agent
scope     list the files changed since start: in the slice, in other slices, and
          outside the plan
project   say whether the folder is in git, then find the uv project at or above it and
          print its tools and the check commands to put in a plan

The plan defaults to .python-agent-tools/plan.yaml at the repository root. Exit codes:
0 done, 1 the plan has problems or files changed outside it, 2 the command could not
run.
"""

import argparse
from dataclasses import dataclass, fields
from enum import IntEnum
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast, runtime_checkable

from python_agent_tools_core.toolchain import (
    UV_LOCK_NAME,
    UV_SETTINGS_NAME,
    UV_TABLE,
    read_toolchain,
)
from test_harness.console import StandardIO

from worker_orchestration.errors import OrchestrationError
from worker_orchestration.plans.briefs import BriefWriter
from worker_orchestration.plans.check_commands import ProjectChecks, describe_project
from worker_orchestration.plans.domain import WorkPlan, WorkSlice
from worker_orchestration.plans.graph import DependencyCycleError, SliceGraph
from worker_orchestration.plans.policy import PlanPolicy
from worker_orchestration.plans.report import (
    describe_issues,
    describe_scope,
    describe_waves,
)
from worker_orchestration.plans.scope import measure_scope
from worker_orchestration.workspace.repository import GitWorkspace
from worker_orchestration.workspace.snapshot import TreeSnapshot
from worker_orchestration.workspace.state import decode_document

if TYPE_CHECKING:
    from collections.abc import Sequence

    from python_agent_tools_core.toolchain import Toolchain

    from worker_orchestration.plans.graph import Waves
    from worker_orchestration.workspace.state import StateFolder


class ExitCode(IntEnum):
    CLEAN = 0
    PROBLEMS = 1
    CANNOT_RUN = 2


class UnknownSliceError(OrchestrationError):
    def __init__(self, *, slice_name: str) -> None:
        self.slice_name = slice_name
        super().__init__(f'the plan has no slice named {slice_name}')


def find_slice(plan: WorkPlan, slice_name: str | None) -> WorkSlice | UnknownSliceError | None:
    if slice_name is None:
        return None

    return plan.find_slice(slice_name) or UnknownSliceError(slice_name=slice_name)


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    workspace: GitWorkspace
    state_folder: StateFolder
    plan_path: Path
    std: StandardIO
    plugin_root: Path | None = None

    @property
    def tools_folder(self) -> Path | None:
        if not self.plugin_root:
            return None

        return self.plugin_root.joinpath('bin')

    def refuse(self, problem: Exception) -> ExitCode:
        self.std.write_error(f'worker-plan: {problem}')
        return ExitCode.CANNOT_RUN

    def load_plan(self) -> WorkPlan | OrchestrationError:
        return decode_document(self.plan_path, WorkPlan, 'write the plan')

    def load_baseline(self) -> TreeSnapshot | OrchestrationError:
        baseline_path = self.state_folder.locate_document('baseline.json')
        return decode_document(baseline_path, TreeSnapshot, 'worker-plan start')

    def schedule_plan(self, plan: WorkPlan) -> Waves | None:
        issues = PlanPolicy(plan=plan).get_plan_issues()
        waves = SliceGraph(plan=plan).schedule_waves()
        if isinstance(waves, DependencyCycleError):
            self.std.write_line(describe_issues(chain(issues, [waves])))
            return None

        if issues:
            self.std.write_line(describe_issues(issues))
            return None

        return waves


@runtime_checkable
class Command(Protocol):
    def run(self, context: CommandContext) -> ExitCode: ...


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

        baseline = context.workspace.take_snapshot()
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

        changed_paths = baseline.find_changed_paths(context.workspace.take_snapshot())
        scope_report = measure_scope(plan, changed_paths, work_slice)
        context.std.write_line(describe_scope(scope_report))
        if scope_report.strayed:
            return ExitCode.PROBLEMS

        return ExitCode.CLEAN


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
                f'worker-plan: only uv projects are supported: {self.root} has no '
                f'{UV_LOCK_NAME}, {UV_SETTINGS_NAME} or [tool.{UV_TABLE}] table; '
                'run `uv lock` there to create uv.lock'
            )
            return ExitCode.CANNOT_RUN

        folder, toolchain = found
        std.write_line(f'project folder: {folder} (run the check commands there)')
        std.write_line(describe_project(ProjectChecks(toolchain=toolchain)))
        return ExitCode.CLEAN


def configure_brief(brief: argparse.ArgumentParser) -> None:
    brief.add_argument('slice_name', metavar='SLICE')
    brief.set_defaults(command=BriefCommand)


def configure_scope(scope: argparse.ArgumentParser) -> None:
    scope.add_argument('--slice', dest='slice_name', help='report for one slice')
    scope.set_defaults(command=ScopeCommand)


def build_parser() -> argparse.ArgumentParser:
    root_option = argparse.ArgumentParser(add_help=False)
    root_option.add_argument(
        '--root', type=Path, default=Path.cwd(), help='any folder in the repository'
    )
    shared = argparse.ArgumentParser(add_help=False, parents=[root_option])
    shared.add_argument('--plan', type=Path, help='default: .python-agent-tools/plan.yaml')
    parser = argparse.ArgumentParser(
        prog='worker-plan',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
        suggest_on_error=True,
    )
    parser.add_argument('--plugin-root', type=Path, help='named in every brief')
    commands = parser.add_subparsers(title='commands', required=True, metavar='COMMAND')
    check = commands.add_parser('check', parents=[shared], help='validate the plan')
    check.set_defaults(command=CheckCommand)
    start = commands.add_parser('start', parents=[shared], help='record the baseline')
    start.set_defaults(command=StartCommand)
    configure_brief(commands.add_parser('brief', parents=[shared], help='print a brief'))
    configure_scope(commands.add_parser('scope', parents=[shared], help='check scope'))
    project = commands.add_parser(
        'project', parents=[root_option], help='print the project tools and check commands'
    )
    project.set_defaults(command=ProjectCommand)
    return parser


def build_command(namespace: argparse.Namespace) -> Command:
    command_type = namespace.command
    arguments = {field.name: getattr(namespace, field.name) for field in fields(command_type)}
    return cast('Command', command_type(**arguments))


def main(argv: Sequence[str] | None = None, *, std: StandardIO | None = None) -> int:
    std = std or StandardIO.auto()
    namespace = build_parser().parse_args(argv)
    if namespace.command is ProjectCommand:
        return ProjectCommand(root=namespace.root.resolve()).run(std)

    workspace = GitWorkspace.discover(namespace.root.resolve())
    if isinstance(workspace, OrchestrationError):
        std.write_error(f'worker-plan: {workspace}')
        return ExitCode.CANNOT_RUN

    state_folder = workspace.state_folder
    context = CommandContext(
        workspace=workspace,
        state_folder=state_folder,
        plan_path=namespace.plan or state_folder.locate_document('plan.yaml'),
        std=std,
        plugin_root=namespace.plugin_root,
    )
    return build_command(namespace).run(context)
