"""Command line for conventions: scan a scope, triage the findings, plan fixes, verify.

scan      check the scope with both idiom checkers, number the findings, and map the
          instruction files that govern each scanned file; --conventions project skips
          the plugin's own rules
add       record a finding judged against an instruction file, or with --source
          review a reviewer's finding, which needs no scan
leave     set findings aside with the reason
report    print the findings record
plan      write the work plan for the picked findings
verify    rescan the picked findings' files: what is fixed, what remains, what is new

State lives in .python-agent-tools/ at the repository root. Exit codes: 0 done, 1
findings remain open (scan, verify), 2 the command could not run.
"""

import argparse
from dataclasses import fields
from pathlib import Path
from typing import TYPE_CHECKING, cast

from test_harness.config import load_project_config
from test_harness.console import StandardIO

from worker_orchestration.cli.conventions_commands import (
    AddCommand,
    CommandContext,
    ExitCode,
    LeaveCommand,
    PlanCommand,
    ReportCommand,
    ScanCommand,
    VerifyCommand,
)
from worker_orchestration.errors import OrchestrationError
from worker_orchestration.findings.store import FindingsStore
from worker_orchestration.workspace.repository import GitWorkspace

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.cli.conventions_commands import (
        Command,
    )


def configure_scan(scan: argparse.ArgumentParser) -> None:
    scan.add_argument('targets', nargs='*', type=Path, metavar='PATH')
    scan.add_argument('--base', help='scan the Python files changed since this revision')
    scan.add_argument(
        '--conventions',
        choices=('project', 'plugin', 'plugin-where-silent'),
        default=None,
        help="the choice a plan records; 'project' skips the plugin's own rules",
    )
    scan.set_defaults(command=ScanCommand)


def configure_add(add: argparse.ArgumentParser) -> None:
    add.add_argument('--path', type=Path, required=True)
    add.add_argument('--line', type=int, required=True)
    add.add_argument('--rule', required=True, help='short name for the convention')
    add.add_argument('--message', required=True, help='what the code does wrong')
    add.add_argument('--source', choices=('instructions', 'review'), default='instructions')
    add.add_argument('--instruction-file', default='', help='required for instructions')
    add.add_argument('--evidence', default='', help='what shows the problem')
    add.add_argument('--severity', choices=('error', 'warning'), default='warning')
    add.add_argument('--write', default='', help='what to write instead')
    add.set_defaults(command=AddCommand)


def configure_leave(leave: argparse.ArgumentParser) -> None:
    leave.add_argument('numbers', nargs='+', type=int, metavar='NUMBER')
    leave.add_argument('--reason', required=True)
    leave.set_defaults(command=LeaveCommand)


def configure_plan(plan: argparse.ArgumentParser) -> None:
    plan.add_argument('--pick', required=True, help="'all', 'errors', numbers or rules")
    plan.set_defaults(command=PlanCommand)


def build_shared_options() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        '--root', type=Path, default=Path.cwd(), help='any folder in the repository'
    )
    shared.add_argument(
        '--format',
        dest='output_format',
        choices=('markdown', 'json'),
        default='markdown',
    )
    return shared


def build_parser() -> argparse.ArgumentParser:
    shared = build_shared_options()
    parser = argparse.ArgumentParser(
        prog='conventions',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
        suggest_on_error=True,
    )
    commands = parser.add_subparsers(title='commands', required=True, metavar='COMMAND')
    configure_scan(commands.add_parser('scan', parents=[shared], help='find violations'))
    configure_add(commands.add_parser('add', parents=[shared], help='record a finding'))
    configure_leave(commands.add_parser('leave', parents=[shared], help='set aside'))
    report = commands.add_parser('report', parents=[shared], help='print the findings')
    report.set_defaults(command=ReportCommand)
    configure_plan(commands.add_parser('plan', parents=[shared], help='plan the fixes'))
    verify = commands.add_parser('verify', parents=[shared], help='recheck the fixes')
    verify.set_defaults(command=VerifyCommand)
    return parser


def build_command(namespace: argparse.Namespace) -> Command:
    command_type = namespace.command
    arguments = {field.name: getattr(namespace, field.name) for field in fields(command_type)}
    return cast('Command', command_type(**arguments))


def main(argv: Sequence[str] | None = None, *, std: StandardIO | None = None) -> int:
    std = std or StandardIO.auto()
    namespace = build_parser().parse_args(argv)
    workspace = GitWorkspace.discover(namespace.root.resolve())
    if isinstance(workspace, OrchestrationError):
        std.write_error(f'conventions: {workspace}')
        return ExitCode.CANNOT_RUN

    project = load_project_config(workspace.root)
    if isinstance(project, Exception):
        std.write_error(f'conventions: {project}')
        return ExitCode.CANNOT_RUN

    context = CommandContext(
        workspace=workspace,
        state_folder=workspace.state_folder,
        findings_store=FindingsStore.for_conventions(workspace.state_folder),
        project=project,
        output_format=namespace.output_format,
        std=std,
    )
    return build_command(namespace).run(context)
