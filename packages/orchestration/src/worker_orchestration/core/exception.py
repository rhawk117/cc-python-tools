"""Failures that stop a command before it can produce its document."""

from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError

from worker_orchestration.schemas.plans import UNFINISHED_MARKER

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from worker_orchestration.schemas.plans import AgentName, ConventionChoice


class OrchestrationError(PythonAgentToolsError):
    pass


class NotARepositoryError(OrchestrationError):
    def __init__(self, *, start: Path) -> None:
        self.start = start
        super().__init__(f'{start} is not inside a git repository')


class MissingDocumentError(OrchestrationError):
    def __init__(self, *, path: Path, producer: str) -> None:
        self.path = path
        self.producer = producer
        super().__init__(f'{path} does not exist; run `{producer}` first')


class InvalidDocumentError(OrchestrationError):
    def __init__(self, *, path: Path, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f'{path} is not valid: {reason}')


class OutsideRepositoryError(OrchestrationError):
    def __init__(self, *, path: Path, root: Path) -> None:
        self.path = path
        self.root = root
        super().__init__(f'{path} is outside the repository root {root}')


class MissingPathError(OrchestrationError):
    def __init__(self, *, path: Path) -> None:
        self.path = path
        super().__init__(f'no such file or folder: {path}')


class UnknownFindingError(OrchestrationError):
    def __init__(self, *, numbers: Iterable[int]) -> None:
        self.numbers = tuple(sorted(numbers))
        listed = ', '.join(map(str, self.numbers))
        super().__init__(f'no finding has the number {listed}')


class UnknownPickError(OrchestrationError):
    def __init__(self, *, terms: Iterable[str]) -> None:
        self.terms = tuple(sorted(terms))
        listed = ', '.join(self.terms)
        super().__init__(f'no finding has the number or rule: {listed}')


class EmptyPickError(OrchestrationError):
    def __init__(self, *, expression: str) -> None:
        self.expression = expression
        super().__init__(f'{expression!r} picks no finding')


class DependencyCycleError(OrchestrationError):
    def __init__(self, *, slice_names: Iterable[str]) -> None:
        self.slice_names = tuple(sorted(slice_names))
        listed = ', '.join(self.slice_names)
        super().__init__(f'these slices wait on each other in a cycle: {listed}')


class DuplicateSliceNameError(OrchestrationError):
    def __init__(self, *, slice_name: str) -> None:
        self.slice_name = slice_name
        super().__init__(f'more than one slice is named {slice_name}')


class UnknownDependencyError(OrchestrationError):
    def __init__(self, *, slice_name: str, dependency: str) -> None:
        self.slice_name = slice_name
        self.dependency = dependency
        super().__init__(f'{slice_name} runs after {dependency}, which no slice is named')


class MissingModuleError(OrchestrationError):
    def __init__(self, *, slice_name: str, agent: AgentName) -> None:
        self.slice_name = slice_name
        self.agent = agent
        super().__init__(f'{slice_name} goes to {agent} but names no module to test')


class UnfinishedSliceError(OrchestrationError):
    def __init__(self, *, slice_name: str, field_name: str) -> None:
        self.slice_name = slice_name
        self.field_name = field_name
        super().__init__(
            f'{slice_name} still has {UNFINISHED_MARKER} in {field_name}; '
            'write it before dispatching'
        )


class FileContentionError(OrchestrationError):
    def __init__(self, *, path: str, first_slice: str, second_slice: str) -> None:
        self.path = path
        self.first_slice = first_slice
        self.second_slice = second_slice
        super().__init__(
            f'{first_slice} and {second_slice} both change {path} and neither runs after the other'
        )


class UnorderedTestSliceError(OrchestrationError):
    def __init__(self, *, test_slice: str, source_slice: str, module: str) -> None:
        self.test_slice = test_slice
        self.source_slice = source_slice
        self.module = module
        super().__init__(
            f'{test_slice} tests {module}, which {source_slice} changes; '
            f'make {test_slice} run after {source_slice}'
        )


class UnsafeSlicePathError(OrchestrationError):
    def __init__(self, *, slice_name: str, path: str) -> None:
        self.slice_name = slice_name
        self.path = path
        super().__init__(
            f'{slice_name} names {path}; write paths relative to the repository root, '
            'with no ./, .. or leading /'
        )


class UnknownRuleError(OrchestrationError):
    def __init__(self, *, rule: str) -> None:
        self.rule = rule
        super().__init__(f'{rule} is not a suite-audit rule')


class SubjectCountError(OrchestrationError):
    def __init__(self, *, location: str, rule: str, count: int) -> None:
        self.location = location
        self.rule = rule
        self.count = count
        super().__init__(f'{location}: {rule} cannot name {count} subject(s)')


class MisplacedCandidateError(OrchestrationError):
    def __init__(self, *, location: str, rule: str, target: str) -> None:
        self.location = location
        self.rule = rule
        self.target = target
        super().__init__(f'{location}: {rule} must point at {target}')


class MissingInstructionFileError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('--instruction-file is required when --source is instructions')


class UnknownSliceError(OrchestrationError):
    def __init__(self, *, slice_name: str) -> None:
        self.slice_name = slice_name
        super().__init__(f'the plan has no slice named {slice_name}')


class ConventionsChangedError(OrchestrationError):
    def __init__(self, *, recorded: ConventionChoice, requested: ConventionChoice) -> None:
        self.recorded = recorded
        self.requested = requested
        super().__init__(
            f'the findings were recorded with --conventions {recorded}, not {requested}; '
            f'pass --conventions {recorded}, or --fresh to start over'
        )


class MissingBaselineCommitError(OrchestrationError):
    def __init__(self, *, commit: str) -> None:
        self.commit = commit
        super().__init__(
            f'the baseline commit {commit} is not in the repository; run `worker-plan start` again'
        )


class CommandTimeoutError(OrchestrationError):
    def __init__(self, *, command: str, seconds: float) -> None:
        self.command = command
        self.seconds = seconds
        super().__init__(
            f'{command!r} ran longer than {seconds:g} seconds; run it again or raise --timeout'
        )


class UnrunnableCommandError(OrchestrationError):
    def __init__(self, *, command: str, exit_code: int) -> None:
        self.command = command
        self.exit_code = exit_code
        super().__init__(
            f'the shell could not run {command!r}, exit code {exit_code}; '
            'correct the command in the plan'
        )


class UnstableCommandError(OrchestrationError):
    def __init__(self, *, command: str) -> None:
        self.command = command
        super().__init__(
            f'{command!r} gave different results in two runs; '
            'make its output stable or remove it from the plan'
        )


class UnrecordedCommandError(OrchestrationError):
    def __init__(self, *, command: str) -> None:
        self.command = command
        super().__init__(f'{command!r} has no recorded output; run `worker-plan start` again')
