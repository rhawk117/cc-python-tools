"""Command line for worker-plan: check a work plan, start it, brief workers, check the work.

check        validate the plan and print the waves it runs in
start        check the plan, run its behavior commands twice and record their output,
             the definitions of the Python files and the working tree as the baseline
brief        print the briefs of one or more slices, ready to hand to worker agents, with
             the findings already fixed in each slice's files
scope        list the files changed since start, committed or not: in the slice, in
             other slices, and outside the plan
behavior     run the behavior commands again and compare their output with the baseline
definitions  list the definitions that moved, changed, went or appeared since start
project      say whether the folder is in git, then find the uv project at or above it
             and print its tools and the check commands to put in a plan

The plan defaults to .python-agent-tools/plan.yaml at the repository root. Exit codes:
0 done, 1 the plan has problems, files changed outside it, a command's output differs or
definitions did more than move, 2 the command could not run.
"""

import argparse
import copy
from pathlib import Path
from typing import TYPE_CHECKING

from python_idioms.adapters.console import StandardIO

from worker_orchestration.adapters.commands import ShellCommandRunner
from worker_orchestration.adapters.repository import GitWorkspace
from worker_orchestration.cli.command_line import (
    build_command,
    build_root_option,
    create_tool_parser,
    refuse,
)
from worker_orchestration.cli.project_command import ProjectCommand
from worker_orchestration.cli.worker_plan_commands import (
    TOOL_NAME,
    BehaviorCommand,
    BriefCommand,
    CheckCommand,
    CommandContext,
    DefinitionsCommand,
    ScopeCommand,
    StartCommand,
)
from worker_orchestration.core.exception import OrchestrationError

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.core.interfaces import Command


def configure_brief(brief: argparse.ArgumentParser) -> None:
    brief.description = 'Print the briefs of one or more slices, each under its own heading.'
    brief.add_argument(
        'slice_names',
        nargs='+',
        metavar='SLICE',
        help='a slice name; several are printed in an order that respects after',
    )
    brief.set_defaults(command=BriefCommand)


def configure_scope(scope: argparse.ArgumentParser) -> None:
    scope.add_argument('--slice', dest='slice_name', help='report for one slice')
    scope.set_defaults(command=ScopeCommand)


def build_timeout_option() -> argparse.ArgumentParser:
    timeout_option = argparse.ArgumentParser(add_help=False)
    timeout_option.add_argument(
        '--timeout',
        dest='timeout_seconds',
        type=float,
        metavar='SECONDS',
        help='how long one behavior command may run (default: 600)',
    )
    return timeout_option


def build_parser() -> argparse.ArgumentParser:
    root_option = build_root_option()
    shared = argparse.ArgumentParser(add_help=False, parents=[root_option])
    shared.add_argument('--plan', type=Path, help='default: .python-agent-tools/plan.yaml')
    timed = [shared, build_timeout_option()]
    parser = create_tool_parser(TOOL_NAME, __doc__)
    parser.add_argument('--plugin-root', type=Path, help='named in every brief')
    parser.set_defaults(timeout_seconds=None)
    commands = parser.add_subparsers(title='commands', required=True, metavar='COMMAND')
    check = commands.add_parser('check', parents=[shared], help='validate the plan')
    check.set_defaults(command=CheckCommand)
    start = commands.add_parser('start', parents=timed, help='record the baseline')
    start.set_defaults(command=StartCommand)
    configure_brief(
        commands.add_parser('brief', parents=[shared], help='print the briefs of slices')
    )
    configure_scope(commands.add_parser('scope', parents=[shared], help='check scope'))
    behavior = commands.add_parser('behavior', parents=timed, help='compare command output')
    behavior.set_defaults(command=BehaviorCommand)
    definitions = commands.add_parser('definitions', parents=[shared], help='compare code')
    definitions.set_defaults(command=DefinitionsCommand)
    project = commands.add_parser(
        'project', parents=[root_option], help='print the project tools and check commands'
    )
    project.set_defaults(command=ProjectCommand)
    return parser


def main(argv: Sequence[str] | None = None, *, std: StandardIO | None = None) -> int:
    std = std or StandardIO.auto()
    namespace = build_parser().parse_args(argv)
    if namespace.command is ProjectCommand:
        return ProjectCommand(root=namespace.root.resolve()).run(std)

    workspace = GitWorkspace.discover(namespace.root.resolve())
    if isinstance(workspace, OrchestrationError):
        return refuse(TOOL_NAME, std, workspace)

    runner = ShellCommandRunner(root=workspace.root)
    if namespace.timeout_seconds is not None:
        runner = copy.replace(runner, timeout_seconds=namespace.timeout_seconds)

    state_folder = workspace.state_folder
    context = CommandContext(
        workspace=workspace,
        state_folder=state_folder,
        plan_path=namespace.plan or state_folder.locate_document('plan.yaml'),
        runner=runner,
        std=std,
        plugin_root=namespace.plugin_root,
    )
    command: Command[CommandContext] = build_command(namespace)
    return command.run(context)
