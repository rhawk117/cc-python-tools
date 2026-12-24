from hypothesis import given
from hypothesis import strategies as st
from worker_orchestration.core.upgrade_exception import (
    FailingSuiteError,
    NoHypothesisError,
    NoPytestError,
    NoUvProjectError,
    UncommittedChangesError,
    WorktreesNotIgnoredError,
)
from worker_orchestration.services.suites.preflight import (
    PreflightPolicy,
    ProjectFacts,
    RepositoryFacts,
)
from worker_orchestration.services.suites.suite_run import SuiteRun

GREEN = SuiteRun(seconds=1.0, passed=frozenset({'test_a'}))
READY_REPOSITORY = RepositoryFacts(has_commit=True, has_test_files=True, ignores_worktrees=True)
READY_PROJECT = ProjectFacts(is_uv_project=True, has_pytest=True, has_hypothesis=True)


def find_issue_types(policy: PreflightPolicy) -> set[type]:
    return {type(issue) for issue in policy.get_preflight_issues()}


class TestPreflightPolicy:
    def test_a_ready_repository_has_no_issue(self) -> None:
        policy = PreflightPolicy(repository=READY_REPOSITORY, project=READY_PROJECT, suite=GREEN)
        assert not policy.get_preflight_issues()

    @given(
        ignores_worktrees=st.booleans(),
        uncommitted=st.lists(st.just('a.py'), max_size=1),
        has_hypothesis=st.booleans(),
        failed=st.frozensets(st.just('test_b')),
    )
    def test_each_blocker_is_reported_whatever_the_others_are(
        self,
        *,
        ignores_worktrees: bool,
        uncommitted: list[str],
        has_hypothesis: bool,
        failed: frozenset[str],
    ) -> None:
        policy = PreflightPolicy(
            repository=RepositoryFacts(
                has_commit=True,
                has_test_files=True,
                ignores_worktrees=ignores_worktrees,
                uncommitted=uncommitted,
            ),
            project=ProjectFacts(
                is_uv_project=True, has_pytest=True, has_hypothesis=has_hypothesis
            ),
            suite=SuiteRun(seconds=1.0, failed=failed),
        )
        blockers = {
            WorktreesNotIgnoredError: not ignores_worktrees,
            UncommittedChangesError: bool(uncommitted),
            NoHypothesisError: not has_hypothesis,
            FailingSuiteError: bool(failed),
        }
        assert find_issue_types(policy) == {kind for kind, holds in blockers.items() if holds}

    def test_a_missing_lock_file_is_the_only_project_issue(self) -> None:
        project = ProjectFacts(is_uv_project=False, has_pytest=False, has_hypothesis=False)
        policy = PreflightPolicy(repository=READY_REPOSITORY, project=project, suite=None)
        assert find_issue_types(policy) == {NoUvProjectError}

    def test_a_project_without_pytest_is_told_to_add_it(self) -> None:
        project = ProjectFacts(is_uv_project=True, has_pytest=False, has_hypothesis=True)
        policy = PreflightPolicy(repository=READY_REPOSITORY, project=project, suite=None)
        assert find_issue_types(policy) == {NoPytestError}
