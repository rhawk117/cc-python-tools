"""One exception class per way an upgrade check can fail."""

from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError

if TYPE_CHECKING:
    from pathlib import Path


class UpgradeError(PythonAgentToolsError):
    pass


class MissingDependencyFileError(UpgradeError):
    def __init__(self, *, folder: Path) -> None:
        self.folder = folder
        super().__init__(f'{folder} has no pyproject.toml or requirements*.txt')


class UnresolvedPackagesError(UpgradeError):
    def __init__(self, *, version: str, output: str) -> None:
        self.version = version
        self.output = output
        super().__init__(f'uv found no set of packages for Python {version}:\n{output.strip()}')


class UvTimeoutError(UpgradeError):
    def __init__(self, *, seconds: float) -> None:
        self.seconds = seconds
        super().__init__(f'uv did not finish within {seconds:g} seconds')


class UvNotFoundError(UpgradeError):
    def __init__(self, *, program: str) -> None:
        self.program = program
        super().__init__(f'{program} is not installed or not on the PATH')


class UnreachableIndexError(UpgradeError):
    def __init__(self, *, address: str, reason: str) -> None:
        self.address = address
        self.reason = reason
        super().__init__(f'cannot read {address}: {reason}')


class InvalidChangeCatalogError(UpgradeError):
    def __init__(self, *, reason: str) -> None:
        self.reason = reason
        super().__init__(f'the bundled change catalog is not valid: {reason}')


class NotAnUpgradeError(UpgradeError):
    def __init__(self, *, since: str, target: str) -> None:
        self.since = since
        self.target = target
        super().__init__(f'{target} is not newer than {since}')
