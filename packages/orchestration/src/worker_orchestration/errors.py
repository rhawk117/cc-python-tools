"""Failures that stop a command before it can produce its document."""

from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError

if TYPE_CHECKING:
    from pathlib import Path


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
