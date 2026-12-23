"""Failures the test-harness command reports instead of measuring the wrong thing."""

from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path


class HarnessError(PythonAgentToolsError):
    pass


class InvalidConfigError(HarnessError):
    def __init__(self, *, path: Path, reason: str) -> None:
        self.path = path
        self.reason = reason
        super().__init__(f'{path}: {reason}')


class MissingTargetError(HarnessError):
    def __init__(self, *, targets: Iterable[Path]) -> None:
        self.targets = tuple(targets)
        names = ', '.join(map(str, self.targets))
        super().__init__(f'no such file or folder: {names}')


class OutsideRootError(HarnessError):
    def __init__(self, *, target: Path, root: Path) -> None:
        self.target = target
        self.root = root
        super().__init__(f'{target} is outside the repository root {root}')


class NoTestsRanError(HarnessError):
    def __init__(self) -> None:
        super().__init__('the selected tests matched nothing, or collection failed')


class BaselineFailedError(HarnessError):
    def __init__(self, *, failing: Iterable[str]) -> None:
        self.failing = frozenset(failing)
        names = ', '.join(sorted(self.failing))
        super().__init__(f'the selected tests must pass before mutation: {names}')


class BaselineTimedOutError(HarnessError):
    def __init__(self, *, timeout_seconds: float) -> None:
        self.timeout_seconds = timeout_seconds
        super().__init__(f'the unmutated tests ran past the {timeout_seconds} s timeout')


class CarryChangesError(HarnessError):
    def __init__(self, *, worktree: Path) -> None:
        self.worktree = worktree
        super().__init__(
            f'the working tree changes do not apply to a fresh worktree at {worktree}; '
            'binary changes cannot be carried, so commit or stash them first'
        )


class WorktreeCreationError(HarnessError):
    def __init__(self, *, reason: str) -> None:
        self.reason = reason
        super().__init__(f'cannot create a scratch worktree: {reason}')


class UnknownRevisionError(HarnessError):
    def __init__(self, *, revision: str) -> None:
        self.revision = revision
        super().__init__(f'no commit named {revision!r}')


class NotARepositoryError(HarnessError):
    def __init__(self, *, path: Path) -> None:
        self.path = path
        super().__init__(f'{path} is not inside a git repository')
