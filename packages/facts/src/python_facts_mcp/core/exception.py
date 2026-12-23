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
