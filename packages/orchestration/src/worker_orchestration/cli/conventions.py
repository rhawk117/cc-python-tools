"""Command line for conventions: scan a scope, triage the findings, plan fixes, verify.

scan      check the scope with both idiom checkers, number the findings, and map the
          instruction files that govern each scanned file; a rescan keeps the numbers
          and verdicts of the record unless --fresh starts over; --conventions project
          skips the plugin's own rules, and no --conventions keeps the recorded choice
add       record a finding judged against an instruction file, or with --source
          review a reviewer's finding, which needs no scan
leave     set findings aside with the reason
close     mark findings as fixed, whatever their source
report    print the findings record
plan      write the work plan for the picked findings; --files-per-slice caps the files
          one slice holds
verify    rescan the picked findings' files: what is fixed, what remains, what is new,
          and record the fixed ones

State lives in .python-agent-tools/ at the repository root. Every command follows the files
git sees as renamed since the record was saved, so a moved file keeps its findings. Exit
codes: 0 done, 1 findings remain open (scan, verify), 2 the command could not run.
"""

import argparse
from pathlib import Path
from typing import TYPE_CHECKING

from python_idioms.adapters.console import StandardIO

from worker_orchestration.cli.command_line import (
    build_command,
    build_report_options,
    create_tool_parser,
    open_checkout,
)
from worker_orchestration.cli.conventions_commands import (
    AddCommand,
    CloseCommand,
    LeaveCommand,
    PlanCommand,
    ReportCommand,
    ScanCommand,
    VerifyCommand,
)
from worker_orchestration.cli.conventions_context import TOOL_NAME, CommandContext
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.services.findings.grouping import SliceLimits
from worker_orchestration.stores.findings import FindingsStore

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.core.interfaces import Command


def configure_scan(scan: argparse.ArgumentParser) -> None:
    scan.add_argument('targets', nargs='*', type=Path, metavar='PATH')
    scan.add_argument('--base', help='scan the Python files changed since this revision')
    scan.add_argument(
        '--conventions',
        choices=('project', 'plugin', 'plugin-where-silent'),
        default=None,
        help="the choice a plan records; 'project' skips the plugin's own rules; "
        'default: the recorded choice',
    )
    scan.add_argument(
        '--fresh',
        action='store_true',
        help='ignore the recorded findings and number from 1',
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


def configure_close(close: argparse.ArgumentParser) -> None:
    close.add_argument('numbers', nargs='+', type=int, metavar='NUMBER')
    close.set_defaults(command=CloseCommand)


def parse_file_limit(text: str) -> int:
    limit = int(text)
    if limit < 1:
        message = f'{limit} is below 1'
        raise argparse.ArgumentTypeError(message)

    return limit


def configure_plan(plan: argparse.ArgumentParser) -> None:
    plan.add_argument('--pick', required=True, help="'all', 'errors', numbers or rules")
    plan.add_argument(
        '--files-per-slice',
        type=parse_file_limit,
        default=SliceLimits().max_files,
        metavar='N',
        help='the most files one slice holds, at least 1; default: %(default)s',
    )
    plan.set_defaults(command=PlanCommand)


def build_parser() -> argparse.ArgumentParser:
    shared = build_report_options()
    parser = create_tool_parser(TOOL_NAME, __doc__)
    commands = parser.add_subparsers(title='commands', required=True, metavar='COMMAND')
    configure_scan(commands.add_parser('scan', parents=[shared], help='find violations'))
    configure_add(commands.add_parser('add', parents=[shared], help='record a finding'))
    configure_leave(commands.add_parser('leave', parents=[shared], help='set aside'))
    configure_close(commands.add_parser('close', parents=[shared], help='mark as fixed'))
    report = commands.add_parser('report', parents=[shared], help='print the findings')
    report.set_defaults(command=ReportCommand)
    configure_plan(commands.add_parser('plan', parents=[shared], help='plan the fixes'))
    verify = commands.add_parser('verify', parents=[shared], help='recheck the fixes')
    verify.set_defaults(command=VerifyCommand)
    return parser


def main(argv: Sequence[str] | None = None, *, std: StandardIO | None = None) -> int:
    std = std or StandardIO.auto()
    namespace = build_parser().parse_args(argv)
    checkout = open_checkout(TOOL_NAME, namespace.root, std)
    if isinstance(checkout, ExitCode):
        return checkout

    context = CommandContext(
        checkout=checkout,
        findings_store=FindingsStore.for_conventions(checkout.state_folder),
        output_format=namespace.output_format,
        std=std,
    )
    command: Command[CommandContext] = build_command(namespace)
    return command.run(context)
