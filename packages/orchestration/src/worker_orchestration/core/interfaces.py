"""The Protocol of the orchestration commands."""

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from worker_orchestration.schemas.domain_types import ExitCode


@runtime_checkable
class Command[Context](Protocol):
    def run(self, context: Context) -> ExitCode: ...
