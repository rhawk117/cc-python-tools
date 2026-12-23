"""The worker-plan project subcommand.

It needs no repository, so it takes only the output streams.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_agent_tools_core.services.toolchain import (
    UV_LOCK_NAME,
    UV_SETTINGS_NAME,
    UV_TABLE,
    read_toolchain,
)

from worker_orchestration.adapters.repository import GitWorkspace
from worker_orchestration.cli.worker_plan_commands import TOOL_NAME
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.services.plans.check_commands import ProjectChecks, describe_project

if TYPE_CHECKING:
    from pathlib import Path

    from python_agent_tools_core.services.toolchain import Toolchain
    from python_idioms.adapters.console import StandardIO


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
