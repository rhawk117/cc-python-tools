"""Runs a behavior command in a shell at the repository root.

On a timeout the shell is stopped. A process it left in the background may live on.
"""

import shutil
import subprocess
from dataclasses import dataclass
from typing import TYPE_CHECKING

from worker_orchestration.core.exception import CommandTimeoutError
from worker_orchestration.schemas.baseline import CommandOutput

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(slots=True, kw_only=True, frozen=True)
class ShellCommandRunner:
    root: Path
    timeout_seconds: float = 600.0

    def run_command(self, command: str) -> CommandOutput | CommandTimeoutError:
        try:
            completed = subprocess.run(  # noqa: S603 - the command comes from the plan the user agreed to
                [shutil.which('sh') or 'sh', '-c', command],
                cwd=self.root,
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return CommandTimeoutError(command=command, seconds=self.timeout_seconds)

        return CommandOutput(
            command=command,
            exit_code=completed.returncode,
            output=completed.stdout.decode(errors='replace'),
        )
