"""Records what the behavior commands print, then reports where a later run differs.

A command is recorded only when two runs agree, so a later difference comes from a
change to the code and not from the command itself.
"""

from dataclasses import dataclass
from itertools import filterfalse
from typing import TYPE_CHECKING

from worker_orchestration.core.exception import (
    CommandTimeoutError,
    UnrecordedCommandError,
    UnrunnableCommandError,
    UnstableCommandError,
)
from worker_orchestration.schemas.base import FrozenStruct
from worker_orchestration.schemas.baseline import CommandOutput

if TYPE_CHECKING:
    from collections.abc import Sequence

    from worker_orchestration.core.interfaces import CommandRunner

UNRUNNABLE_EXIT_CODES = frozenset({126, 127})

type RecordingProblem = CommandTimeoutError | UnrunnableCommandError | UnstableCommandError
type ComparisonProblem = CommandTimeoutError | UnrecordedCommandError


class OutputDifference(FrozenStruct, frozen=True):
    before: CommandOutput
    after: CommandOutput


@dataclass(slots=True, kw_only=True, frozen=True)
class BehaviorCheck:
    runner: CommandRunner

    def record_output(self, command: str) -> CommandOutput | RecordingProblem:
        first_output = self.runner.run_command(command)
        if isinstance(first_output, CommandTimeoutError):
            return first_output

        if first_output.exit_code in UNRUNNABLE_EXIT_CODES:
            return UnrunnableCommandError(command=command, exit_code=first_output.exit_code)

        second_output = self.runner.run_command(command)
        if isinstance(second_output, CommandTimeoutError):
            return second_output

        if first_output != second_output:
            return UnstableCommandError(command=command)

        return first_output

    def record_outputs(self, commands: Sequence[str]) -> Sequence[CommandOutput] | RecordingProblem:
        pending_outputs = map(self.record_output, commands)
        outputs: list[CommandOutput] = []
        while isinstance(output := next(pending_outputs, None), CommandOutput):
            outputs.append(output)

        return outputs if output is None else output

    def find_differences(
        self, commands: Sequence[str], recorded: Sequence[CommandOutput]
    ) -> Sequence[OutputDifference] | ComparisonProblem:
        recorded_outputs = {output.command: output for output in recorded}
        unrecorded_command = next(filterfalse(recorded_outputs.__contains__, commands), None)
        if unrecorded_command is not None:
            return UnrecordedCommandError(command=unrecorded_command)

        pending_outputs = map(self.runner.run_command, commands)
        differences: list[OutputDifference] = []
        while isinstance(after := next(pending_outputs, None), CommandOutput):
            before = recorded_outputs[after.command]
            if before != after:
                differences.append(OutputDifference(before=before, after=after))

        return differences if after is None else after
