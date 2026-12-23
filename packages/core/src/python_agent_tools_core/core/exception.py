"""Failures shared across the workspace's tools, with messages safe to show the calling model."""


class PythonAgentToolsError(Exception):
    pass


class InvalidVersionError(PythonAgentToolsError, ValueError):
    def __init__(self, *, version: str) -> None:
        self.version = version
        super().__init__(f'{version!r} is not a Python 3 minor version such as 3.13.')


class VersionRequiredError(PythonAgentToolsError):
    def __init__(self, *, reason: str) -> None:
        self.reason = reason
        super().__init__(
            'Pass version, a Python minor version such as 3.13:'
            f' no default was found because {reason}.'
        )


class PathOutsideProjectError(PythonAgentToolsError):
    def __init__(self, *, path: str) -> None:
        self.path = path
        super().__init__(
            f'{path} is outside the project root; the tools read only paths inside it.'
        )
