"""Command line for suite-audit: find what a test suite should become, then plan it.

scan      number parametrize tables, example clusters, round-trip pairs and
          state-machine candidates in the scope
worth     add dead weight from `test-harness mutants --format json` reports
add       record a candidate found by reading the code, checked against the rules
leave     set candidates aside with the reason
report    print the audit record
plan      write a work plan of tiny slices for the picked candidates; refuses any
          candidate that names the wrong number of subjects or the wrong kind of file

State lives in .python-agent-tools/ at the repository root. Exit codes: 0 done, 1
candidates remain open (scan, worth), 2 the command could not run.
"""

import argparse
from dataclasses import fields
from pathlib import Path
from typing import TYPE_CHECKING, cast

from test_harness.config import load_project_config
from test_harness.console import StandardIO

from worker_orchestration.cli.suite_audit_commands import (
    AddCommand,
    CommandContext,
    ExitCode,
    LeaveCommand,
    PlanCommand,
    ReportCommand,
    ScanCommand,
    WorthCommand,
)
from worker_orchestration.errors import OrchestrationError
from worker_orchestration.findings.store import FindingsStore
from worker_orchestration.suites.rules import ADDABLE_RULES
from worker_orchestration.workspace.repository import GitWorkspace

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.cli.suite_audit_commands import (
        Command,
    )


def configure_scan(scan: argparse.ArgumentParser) -> None:
    scan.add_argument('targets', nargs='*', type=Path, metavar='PATH')
    scan.add_argument('--base', help='audit the Python files changed since this revision')
    scan.set_defaults(command=ScanCommand)


def configure_worth(worth: argparse.ArgumentParser) -> None:
    worth.add_argument('reports', nargs='+', type=Path, metavar='REPORT')
    worth.set_defaults(command=WorthCommand)


def configure_add(add: argparse.ArgumentParser) -> None:
    add.add_argument('--path', type=Path, required=True)
    add.add_argument('--line', type=int, required=True)
    add.add_argument('--rule', choices=ADDABLE_RULES, required=True)
    add.add_argument('--message', required=True, help='what the property would claim')
    add.add_argument(
        '--subject',
        dest='subjects',
        action='append',
        required=True,
        help='a test, class or function the candidate is about; repeat for more',
    )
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
        prog='suite-audit',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
        suggest_on_error=True,
    )
    commands = parser.add_subparsers(title='commands', required=True, metavar='COMMAND')
    configure_scan(commands.add_parser('scan', parents=[shared], help='find candidates'))
    configure_worth(commands.add_parser('worth', parents=[shared], help='add dead weight'))
    configure_add(commands.add_parser('add', parents=[shared], help='record a candidate'))
    configure_leave(commands.add_parser('leave', parents=[shared], help='set aside'))
    report = commands.add_parser('report', parents=[shared], help='print the candidates')
    report.set_defaults(command=ReportCommand)
    configure_plan(commands.add_parser('plan', parents=[shared], help='plan the slices'))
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
        std.write_error(f'suite-audit: {workspace}')
        return ExitCode.CANNOT_RUN

    project = load_project_config(workspace.root)
    if isinstance(project, Exception):
        std.write_error(f'suite-audit: {project}')
        return ExitCode.CANNOT_RUN

    context = CommandContext(
        workspace=workspace,
        state_folder=workspace.state_folder,
        findings_store=FindingsStore.for_suite_audit(workspace.state_folder),
        project=project,
        output_format=namespace.output_format,
        std=std,
    )
    return build_command(namespace).run(context)
