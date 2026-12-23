"""Tool call failures whose messages are safe to show the calling model."""

from python_agent_tools_core.core.exception import PythonAgentToolsError
from python_agent_tools_core.services.project import PROJECT_ROOT_VARIABLE


class ProjectRootUnsetError(PythonAgentToolsError):
    def __init__(self) -> None:
        super().__init__(f'{PROJECT_ROOT_VARIABLE} is not set, so there is no project to read')


class ProjectRootRelativeError(PythonAgentToolsError):
    def __init__(self, *, declared: str) -> None:
        self.declared = declared
        super().__init__(f'{PROJECT_ROOT_VARIABLE} must be an absolute path, not {declared!r}')


class ProjectRootMissingError(PythonAgentToolsError):
    def __init__(self, *, declared: str) -> None:
        self.declared = declared
        super().__init__(f'{PROJECT_ROOT_VARIABLE} {declared!r} is not a directory')


class TargetPathMissingError(PythonAgentToolsError):
    def __init__(self, *, path: str) -> None:
        self.path = path
        super().__init__(f'{path} does not exist in the project')


class DocumentChoiceError(PythonAgentToolsError):
    def __init__(self) -> None:
        super().__init__('give exactly one of path and text')


class InvalidBudgetError(PythonAgentToolsError):
    def __init__(self, *, budget: int, minimum: int) -> None:
        self.budget = budget
        self.minimum = minimum
        super().__init__(f'output budget must be at least {minimum} tokens')


class BudgetExceededError(PythonAgentToolsError):
    def __init__(self, *, budget: int) -> None:
        self.budget = budget
        super().__init__(f'counts response does not fit within {budget} tokens')


class UnstableTokenEstimateError(PythonAgentToolsError):
    def __init__(self) -> None:
        super().__init__('output token estimate did not stabilize')


class UnknownTargetPathsError(PythonAgentToolsError):
    def __init__(self, *, paths: frozenset[str]) -> None:
        self.paths = paths
        super().__init__(f'not discovered project modules: {", ".join(sorted(paths))}')


class CitationDocumentMissingError(PythonAgentToolsError):
    def __init__(self, *, path: str) -> None:
        self.path = path
        super().__init__(f'citation document {path} is not a file')


class CitationDocumentUnreadableError(PythonAgentToolsError):
    def __init__(self, *, document: str, reason: str) -> None:
        self.document = document
        self.reason = reason
        super().__init__(f'citation document {document} is not readable: {reason}')
