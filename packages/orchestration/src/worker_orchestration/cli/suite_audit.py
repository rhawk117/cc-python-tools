"""Command line for suite-audit: move a test suite to properties without losing a check.

preflight  check everything the upgrade needs, weigh the suite and lock regression tests
scan       number parametrize tables, example clusters, round-trip pairs and
           state-machine candidates in the scope
triage     write one question file per reader and list the readers left to send
answered   mark readers as answered
add        record a candidate a reader or the user found, checked against the rules
leave      set candidates aside with the reason
measure    plant faults in the modules behind the open candidates, record what the tests
           catch, and add the tests that catch nothing of their own as dead weight
report     print the candidates
plan       write a work plan of tiny slices for the picked candidates
approve    record that the user approved the plan and how many lines it may add
compare    check that the suite is no worse and no heavier than at preflight
status     print which steps are done and what comes next

State lives in .python-agent-tools/ at the repository root. Exit codes: 0 done, 1 not
ready (preflight) or worse than before (compare), 2 the command could not run.
"""

import argparse
from pathlib import Path
from typing import TYPE_CHECKING, get_args

from python_idioms.adapters.console import StandardIO

from worker_orchestration.adapters.commands import ShellCommandRunner
from worker_orchestration.cli.command_line import (
    build_command,
    build_report_options,
    create_tool_parser,
    open_checkout,
)
from worker_orchestration.cli.suite_audit_commands import (
    AddCommand,
    AnsweredCommand,
    LeaveCommand,
    ReportCommand,
    ScanCommand,
    TriageCommand,
)
from worker_orchestration.cli.suite_audit_context import TOOL_NAME, CommandContext
from worker_orchestration.cli.suite_measure_commands import CompareCommand, MeasureCommand
from worker_orchestration.cli.suite_plan_commands import (
    ApproveCommand,
    PlanCommand,
    StatusCommand,
)
from worker_orchestration.cli.suite_preflight_command import PreflightCommand
from worker_orchestration.schemas.candidate_rules import ADDABLE_RULES
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.plans import ConventionChoice
from worker_orchestration.stores.findings import FindingsStore
from worker_orchestration.stores.upgrade import UpgradeStore

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.core.interfaces import Command

SUITE_TIMEOUT_SECONDS = 3600.0
DEFAULT_MAX_MUTANTS = 60


def parse_count(text: str) -> int:
    if not text.isdigit():
        message = f'expected a whole number, got {text!r}'
        raise argparse.ArgumentTypeError(message)

    return int(text)


def configure_preflight(preflight: argparse.ArgumentParser) -> None:
    preflight.add_argument(
        '--fresh', action='store_true', help='drop the upgrade in progress and start over'
    )
    preflight.set_defaults(command=PreflightCommand)


def configure_scan(scan: argparse.ArgumentParser) -> None:
    scan.add_argument('targets', nargs='*', type=Path, metavar='PATH')
    scan.add_argument('--base', help='audit the Python files changed since this revision')
    scan.set_defaults(command=ScanCommand)


def configure_answered(answered: argparse.ArgumentParser) -> None:
    answered.add_argument('readers', nargs='+', type=parse_count, metavar='READER')
    answered.set_defaults(command=AnsweredCommand)


def configure_add(add: argparse.ArgumentParser) -> None:
    add.add_argument('--path', type=Path, required=True)
    add.add_argument('--rule', choices=ADDABLE_RULES, required=True)
    add.add_argument('--message', required=True, help='what is wrong, or what should hold')
    add.add_argument(
        '--subject',
        dest='subjects',
        action='extend',
        nargs='+',
        required=True,
        help='the tests, classes or functions the candidate is about',
    )
    add.set_defaults(command=AddCommand)


def configure_leave(leave: argparse.ArgumentParser) -> None:
    leave.add_argument('numbers', nargs='+', type=int, metavar='NUMBER')
    leave.add_argument('--reason', required=True)
    leave.set_defaults(command=LeaveCommand)


def configure_measure(measure: argparse.ArgumentParser) -> None:
    measure.add_argument(
        '--module',
        dest='modules',
        action='append',
        type=Path,
        default=[],
        help='measure this source file; repeat for more',
    )
    measure.add_argument(
        '--all',
        dest='every_module',
        action='store_true',
        help='measure every module the scanned tests import',
    )
    measure.add_argument(
        '--max-mutants',
        type=parse_count,
        default=DEFAULT_MAX_MUTANTS,
        help='sample a module with more faults than this (default: %(default)s)',
    )
    measure.set_defaults(command=MeasureCommand)


def configure_plan(plan: argparse.ArgumentParser) -> None:
    plan.add_argument('--pick', required=True, help="'all', numbers, ranges or rules")
    plan.add_argument(
        '--conventions',
        choices=get_args(ConventionChoice.__value__),
        default='plugin-where-silent',
    )
    plan.set_defaults(command=PlanCommand)


def configure_approve(approve: argparse.ArgumentParser) -> None:
    approve.add_argument(
        '--lines', type=parse_count, default=0, help='lines of tests the user lets the plan add'
    )
    approve.set_defaults(command=ApproveCommand)


def build_parser() -> argparse.ArgumentParser:
    shared = build_report_options()
    parser = create_tool_parser(TOOL_NAME, __doc__)
    commands = parser.add_subparsers(title='commands', required=True, metavar='COMMAND')
    configure_preflight(commands.add_parser('preflight', parents=[shared], help='check first'))
    configure_scan(commands.add_parser('scan', parents=[shared], help='find candidates'))
    triage = commands.add_parser('triage', parents=[shared], help='list the readers to send')
    triage.set_defaults(command=TriageCommand)
    configure_answered(commands.add_parser('answered', parents=[shared], help='mark readers'))
    configure_add(commands.add_parser('add', parents=[shared], help='record a candidate'))
    configure_leave(commands.add_parser('leave', parents=[shared], help='set aside'))
    configure_measure(commands.add_parser('measure', parents=[shared], help='plant faults'))
    report = commands.add_parser('report', parents=[shared], help='print the candidates')
    report.set_defaults(command=ReportCommand)
    configure_plan(commands.add_parser('plan', parents=[shared], help='plan the slices'))
    configure_approve(commands.add_parser('approve', parents=[shared], help='record approval'))
    compare = commands.add_parser('compare', parents=[shared], help='check before and after')
    compare.set_defaults(command=CompareCommand)
    status = commands.add_parser('status', parents=[shared], help='print the next step')
    status.set_defaults(command=StatusCommand)
    return parser


def main(argv: Sequence[str] | None = None, *, std: StandardIO | None = None) -> int:
    std = std or StandardIO.auto()
    namespace = build_parser().parse_args(argv)
    checkout = open_checkout(TOOL_NAME, namespace.root, std)
    if isinstance(checkout, ExitCode):
        return checkout

    root = checkout.workspace.root
    context = CommandContext(
        checkout=checkout,
        start=namespace.root.resolve(),
        findings_store=FindingsStore.for_suite_audit(checkout.state_folder),
        upgrade_store=UpgradeStore(state_folder=checkout.state_folder),
        runner=ShellCommandRunner(root=root, timeout_seconds=SUITE_TIMEOUT_SECONDS),
        output_format=namespace.output_format,
        std=std,
    )
    command: Command[CommandContext] = build_command(namespace)
    return command.run(context)
