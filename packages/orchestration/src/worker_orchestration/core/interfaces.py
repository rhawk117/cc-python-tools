"""The Protocols of the orchestration commands and of running a shell command."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from worker_orchestration.core.exception import CommandTimeoutError
    from worker_orchestration.schemas.baseline import CommandOutput
    from worker_orchestration.schemas.domain_types import ExitCode


@runtime_checkable
class Command[Context](Protocol):
    def run(self, context: Context) -> ExitCode: ...


@runtime_checkable
class CommandRunner(Protocol):
    def run_command(self, command: str) -> CommandOutput | CommandTimeoutError: ...
