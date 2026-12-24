"""What every suite-audit command runs in: the checkout, the run's stores and the streams.

The project folder is the nearest folder with a uv.lock, from where the command was started
up to the repository root, and the repository root when there is none.
"""

import shlex
from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_agent_tools_core.services.toolchain import read_toolchain

from worker_orchestration.cli.command_line import emit_report, refuse
from worker_orchestration.cli.project_command import find_uv_project
from worker_orchestration.core.exception import OrchestrationError
from worker_orchestration.services.findings.report import FindingsReport
from worker_orchestration.services.plans.check_commands import ProjectChecks
from worker_orchestration.services.suites.audit import SuiteAuditor
from worker_orchestration.services.suites.current_suite import CurrentSuite
from worker_orchestration.services.suites.regressions import name_locked
from worker_orchestration.services.suites.suite_run import SuiteRunner

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from python_idioms.adapters.console import StandardIO

    from worker_orchestration.cli.command_line import ProjectCheckout
    from worker_orchestration.core.interfaces import CommandRunner
    from worker_orchestration.schemas.domain_types import ExitCode, OutputFormat
    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.schemas.upgrade import UpgradeState
    from worker_orchestration.stores.findings import FindingsStore
    from worker_orchestration.stores.upgrade import UpgradeStore

TOOL_NAME = 'suite-audit'
REPORT_TITLE = 'Test suite candidates'


@dataclass(slots=True, kw_only=True, frozen=True)
class UpgradeRun:
    state: UpgradeState
    record: FindingsRecord


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    checkout: ProjectCheckout
    start: Path
    findings_store: FindingsStore
    upgrade_store: UpgradeStore
    runner: CommandRunner
    output_format: OutputFormat
    std: StandardIO

    @property
    def root(self) -> Path:
        return self.checkout.workspace.root

    @property
    def project_folder(self) -> Path:
        found = find_uv_project(self.start, self.root)
        if found is None:
            return self.root

        folder, _ = found
        return folder

    @property
    def suite(self) -> CurrentSuite:
        return CurrentSuite(
            workspace=self.checkout.workspace,
            python_scope=self.checkout.python_scope,
            project_folder=self.project_folder,
        )

    @property
    def suite_runner(self) -> SuiteRunner:
        return SuiteRunner(
            runner=self.runner,
            pytest_command=self.checkout.project.mutation.command,
            folder=self.project_folder,
            report=self.checkout.state_folder.create().joinpath('junit.xml'),
        )

    def list_check_commands(self) -> tuple[str, ...]:
        folder = self.project_folder
        commands = ProjectChecks(toolchain=read_toolchain(folder)).check_commands
        if folder == self.root:
            return commands

        relative = shlex.quote(folder.relative_to(self.root).as_posix())
        return tuple(f'cd {relative} && {command}' for command in commands)

    def refuse(self, problem: Exception) -> ExitCode:
        return refuse(TOOL_NAME, self.std, problem)

    def emit_record(self, record: FindingsRecord) -> ExitCode:
        report = FindingsReport(record=record, title=REPORT_TITLE)
        return emit_report(self.std, self.output_format, report)

    def load_run(self) -> UpgradeRun | OrchestrationError:
        state = self.upgrade_store.load_state()
        if isinstance(state, OrchestrationError):
            return state

        record = self.findings_store.load_record()
        if isinstance(record, OrchestrationError):
            return record

        return UpgradeRun(state=state, record=record)

    def create_auditor(self, state: UpgradeState) -> SuiteAuditor:
        return SuiteAuditor(
            workspace=self.checkout.workspace,
            python_scope=self.checkout.python_scope,
            locked=name_locked(state.locked),
        )


def print_lines(std: StandardIO, lines: Sequence[str]) -> None:
    std.write_line('\n'.join(lines))
