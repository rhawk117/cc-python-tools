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

from pathlib import Path
from typing import TYPE_CHECKING

from python_idioms.adapters.console import StandardIO

from worker_orchestration.cli.command_line import (
    build_command,
    build_report_options,
    create_tool_parser,
    open_checkout,
)
from worker_orchestration.cli.suite_audit_commands import (
    TOOL_NAME,
    AddCommand,
    CommandContext,
    LeaveCommand,
    PlanCommand,
    ReportCommand,
    ScanCommand,
    WorthCommand,
)
from worker_orchestration.schemas.candidate_rules import ADDABLE_RULES
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.stores.findings import FindingsStore

if TYPE_CHECKING:
    import argparse
    from collections.abc import Sequence

    from worker_orchestration.core.interfaces import Command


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


def build_parser() -> argparse.ArgumentParser:
    shared = build_report_options()
    parser = create_tool_parser(TOOL_NAME, __doc__)
    commands = parser.add_subparsers(title='commands', required=True, metavar='COMMAND')
    configure_scan(commands.add_parser('scan', parents=[shared], help='find candidates'))
    configure_worth(commands.add_parser('worth', parents=[shared], help='add dead weight'))
    configure_add(commands.add_parser('add', parents=[shared], help='record a candidate'))
    configure_leave(commands.add_parser('leave', parents=[shared], help='set aside'))
    report = commands.add_parser('report', parents=[shared], help='print the candidates')
    report.set_defaults(command=ReportCommand)
    configure_plan(commands.add_parser('plan', parents=[shared], help='plan the slices'))
    return parser


def main(argv: Sequence[str] | None = None, *, std: StandardIO | None = None) -> int:
    std = std or StandardIO.auto()
    namespace = build_parser().parse_args(argv)
    checkout = open_checkout(TOOL_NAME, namespace.root, std)
    if isinstance(checkout, ExitCode):
        return checkout

    context = CommandContext(
        checkout=checkout,
        findings_store=FindingsStore.for_suite_audit(checkout.state_folder),
        output_format=namespace.output_format,
        std=std,
    )
    command: Command[CommandContext] = build_command(namespace)
    return command.run(context)
