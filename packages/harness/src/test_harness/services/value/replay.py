"""History replay: re-applies the bug a past fix commit removed, in a scratch worktree
that carries the working tree's changes, and checks that the tests fail against it.

Only the fix's non-test changes are reversed, so the tests under evaluation are the ones
on disk now.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from test_harness.adapters.runner import PytestRunner

if TYPE_CHECKING:
    from test_harness.adapters.repository import FixCommit, GitRepository
    from test_harness.schemas.config import MutationSettings, SuitePaths

type ReplayStatus = Literal['caught', 'missed', 'tests-only', 'does-not-apply', 'no-tests-ran']


@dataclass(slots=True, kw_only=True, frozen=True)
class ReplayResult:
    commit: FixCommit
    status: ReplayStatus
    failing_tests: frozenset[str] = frozenset()


@dataclass(slots=True, kw_only=True, frozen=True)
class HistoryReplay:
    repository: GitRepository
    suite_paths: SuitePaths
    settings: MutationSettings
    tests: tuple[str, ...]

    def replay_commits(self, commits: list[FixCommit]) -> list[ReplayResult]:
        return list(map(self.replay, commits))

    def replay(self, commit: FixCommit) -> ReplayResult:
        if not (patch := self.repository.reverse_source_patch(commit, self.suite_paths)):
            return ReplayResult(commit=commit, status='tests-only')
        with self.repository.scratch_worktree(carry_working_changes=True) as worktree:
            if not worktree.apply_patch(patch):
                return ReplayResult(commit=commit, status='does-not-apply')
            outcome = PytestRunner(root=worktree.root, settings=self.settings).run(self.tests)
        if not (outcome.ran_tests or outcome.timed_out):
            return ReplayResult(commit=commit, status='no-tests-ran')
        status: ReplayStatus = 'caught' if outcome.caught_fault else 'missed'
        return ReplayResult(commit=commit, status=status, failing_tests=outcome.failed)
