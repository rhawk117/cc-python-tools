"""Test support for behavior commands: a runner that answers from a script.

Imported by the behavior check tests.
"""

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping, Sequence

    from worker_orchestration.core.exception import CommandTimeoutError
    from worker_orchestration.schemas.baseline import CommandOutput

type RunResult = CommandOutput | CommandTimeoutError


@dataclass(slots=True, kw_only=True, frozen=True)
class ScriptedRunner:
    scripts: Mapping[str, Sequence[RunResult]]
    ran_commands: list[str] = field(default_factory=list)

    def run_command(self, command: str) -> RunResult:
        script = self.scripts[command]
        earlier_runs = self.ran_commands.count(command)
        self.ran_commands.append(command)
        return script[min(earlier_runs, len(script) - 1)]


def create_steady_runner(outputs: Iterable[CommandOutput]) -> ScriptedRunner:
    return ScriptedRunner(scripts={output.command: (output,) for output in outputs})


def create_runner_with_script(
    outputs: Iterable[CommandOutput], command: str, script: Sequence[RunResult]
) -> ScriptedRunner:
    scripts: dict[str, Sequence[RunResult]] = {output.command: (output,) for output in outputs}
    scripts[command] = script
    return ScriptedRunner(scripts=scripts)
