"""The command-line scaffolding the conventions, suite-audit and worker-plan tools share."""

import argparse
from dataclasses import dataclass, fields
from enum import IntEnum
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, cast, runtime_checkable

import msgspec
from test_harness.schemas.config import load_project_config

from worker_orchestration.errors import OrchestrationError
from worker_orchestration.workspace.repository import GitWorkspace
from worker_orchestration.workspace.scope import PythonScope

if TYPE_CHECKING:
    from python_idioms.adapters.console import StandardIO
    from test_harness.schemas.config import ProjectConfig

    from worker_orchestration.findings.report import FindingsReport
    from worker_orchestration.workspace.state import StateFolder

type OutputFormat = Literal['markdown', 'json']


class ExitCode(IntEnum):
    CLEAN = 0
    PROBLEMS = 1
    CANNOT_RUN = 2


@runtime_checkable
class Command[Context](Protocol):
    def run(self, context: Context) -> ExitCode: ...


def build_command[Context](namespace: argparse.Namespace) -> Command[Context]:
    command_type = namespace.command
    arguments = {field.name: getattr(namespace, field.name) for field in fields(command_type)}
    return cast('Command[Context]', command_type(**arguments))


def refuse(tool_name: str, std: StandardIO, problem: Exception) -> ExitCode:
    std.write_error(f'{tool_name}: {problem}')
    return ExitCode.CANNOT_RUN


def emit_report(std: StandardIO, output_format: OutputFormat, report: FindingsReport) -> ExitCode:
    if output_format == 'json':
        std.write_line(msgspec.json.encode(report.record).decode())
        return ExitCode.CLEAN

    std.write_line(report.render_markdown())
    return ExitCode.CLEAN


def build_root_option() -> argparse.ArgumentParser:
    root_option = argparse.ArgumentParser(add_help=False)
    root_option.add_argument(
        '--root', type=Path, default=Path.cwd(), help='any folder in the repository'
    )
    return root_option


def build_report_options() -> argparse.ArgumentParser:
    report_options = argparse.ArgumentParser(add_help=False, parents=[build_root_option()])
    report_options.add_argument(
        '--format',
        dest='output_format',
        choices=('markdown', 'json'),
        default='markdown',
    )
    return report_options


def create_tool_parser(tool_name: str, description: str | None) -> argparse.ArgumentParser:
    return argparse.ArgumentParser(
        prog=tool_name,
        description=description,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
        suggest_on_error=True,
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectCheckout:
    workspace: GitWorkspace
    project: ProjectConfig

    @property
    def state_folder(self) -> StateFolder:
        return self.workspace.state_folder

    @property
    def python_scope(self) -> PythonScope:
        return PythonScope(workspace=self.workspace, project=self.project)

    def list_tracked_paths(self) -> frozenset[str]:
        return self.workspace.list_tracked_paths()


def open_checkout(tool_name: str, root: Path, std: StandardIO) -> ProjectCheckout | ExitCode:
    workspace = GitWorkspace.discover(root.resolve())
    if isinstance(workspace, OrchestrationError):
        return refuse(tool_name, std, workspace)

    project = load_project_config(workspace.root)
    if isinstance(project, Exception):
        return refuse(tool_name, std, project)

    return ProjectCheckout(workspace=workspace, project=project)
