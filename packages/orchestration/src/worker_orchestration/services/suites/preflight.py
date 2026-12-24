"""Everything that would stop an upgrade later, checked before it starts and reported at once."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from worker_orchestration.core.upgrade_exception import (
    FailingSuiteError,
    NoCommitError,
    NoHypothesisError,
    NoPytestError,
    NoTestFilesError,
    NoUvProjectError,
    UncommittedChangesError,
    WorktreesNotIgnoredError,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from worker_orchestration.core.exception import OrchestrationError
    from worker_orchestration.services.suites.suite_run import SuiteRun

type SuiteOutcome = SuiteRun | OrchestrationError


@dataclass(slots=True, kw_only=True, frozen=True)
class RepositoryFacts:
    has_commit: bool
    has_test_files: bool
    ignores_worktrees: bool
    uncommitted: Sequence[str] = ()


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectFacts:
    is_uv_project: bool
    has_pytest: bool
    has_hypothesis: bool

    @property
    def can_run_suite(self) -> bool:
        return self.is_uv_project and self.has_pytest


@dataclass(slots=True, kw_only=True, frozen=True)
class PreflightPolicy:
    repository: RepositoryFacts
    project: ProjectFacts
    suite: SuiteOutcome | None

    def find_project_issues(self) -> Iterator[OrchestrationError]:
        if not self.project.is_uv_project:
            yield NoUvProjectError()
            return

        if not self.project.has_pytest:
            yield NoPytestError()

        if not self.project.has_hypothesis:
            yield NoHypothesisError()

    def find_repository_issues(self) -> Iterator[OrchestrationError]:
        if not self.repository.has_commit:
            yield NoCommitError()

        if not self.repository.has_test_files:
            yield NoTestFilesError()

        if self.repository.uncommitted:
            yield UncommittedChangesError(paths=self.repository.uncommitted)

        if not self.repository.ignores_worktrees:
            yield WorktreesNotIgnoredError()

    def find_suite_issues(self) -> Iterator[OrchestrationError]:
        if isinstance(self.suite, Exception):
            yield self.suite
            return

        if self.suite is not None and self.suite.failed:
            yield FailingSuiteError(tests=self.suite.failed)

    def get_preflight_issues(self) -> list[OrchestrationError]:
        return [
            *self.find_project_issues(),
            *self.find_repository_issues(),
            *self.find_suite_issues(),
        ]
