"""The suite-audit command that starts an upgrade, or lists everything that blocks it."""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_agent_tools_core.services.toolchain import UV_LOCK_NAME, read_toml

from worker_orchestration.adapters.history import FixHistory
from worker_orchestration.cli.suite_audit_context import print_lines
from worker_orchestration.core.exception import MissingDocumentError, OrchestrationError
from worker_orchestration.core.upgrade_exception import RunInProgressError
from worker_orchestration.schemas.domain_types import ExitCode
from worker_orchestration.schemas.upgrade import SuiteWeight, UpgradeState
from worker_orchestration.services.suites.preflight import (
    PreflightPolicy,
    ProjectFacts,
    RepositoryFacts,
)
from worker_orchestration.services.suites.regressions import RegressionSearch

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.cli.suite_audit_context import CommandContext
    from worker_orchestration.services.suites.suite_run import SuiteRun

WORKTREE_PROBE = '.claude/worktrees/probe'


def read_project_facts(folder: Path) -> ProjectFacts:
    lock_file = folder.joinpath(UV_LOCK_NAME)
    packages = read_toml(lock_file).get('package', [])
    names = {package.get('name') for package in packages}
    return ProjectFacts(
        is_uv_project=lock_file.is_file(),
        has_pytest='pytest' in names,
        has_hypothesis='hypothesis' in names,
    )


def read_repository_facts(context: CommandContext) -> RepositoryFacts:
    workspace = context.checkout.workspace
    changed = map(context.root.joinpath, workspace.take_snapshot().files)
    return RepositoryFacts(
        has_commit=workspace.head_commit is not None,
        has_test_files=bool(context.suite.test_files),
        ignores_worktrees=workspace.repository.path_is_ignored(WORKTREE_PROBE),
        uncommitted=[
            path.relative_to(context.root).as_posix()
            for path in changed
            if path.is_file() or not path.exists()
        ],
    )


@dataclass(slots=True, kw_only=True, frozen=True)
class PreflightCommand:
    fresh: bool

    def is_blocked_by(self, state: UpgradeState | OrchestrationError) -> bool:
        if self.fresh or isinstance(state, MissingDocumentError):
            return False

        return isinstance(state, OrchestrationError) or not state.compared

    def start_run(self, context: CommandContext, suite: SuiteRun) -> ExitCode:
        history = FixHistory(
            repository=context.checkout.workspace.repository,
            test_globs=context.checkout.project.tests,
        )
        search = RegressionSearch(
            surveys=context.suite.surveys, fixed_files=history.list_fixed_files()
        )
        weight = SuiteWeight(lines=context.suite.count_lines(), seconds=suite.seconds)
        locked = search.lock_tests()
        context.upgrade_store.clear_run()
        context.upgrade_store.save_state(UpgradeState(before=weight, locked=locked))
        lines = [
            f'ready: {len(suite.passed)} tests, {weight.seconds:.1f} s, {weight.lines} lines',
            f'{len(locked)} regression test(s) stay as they are:',
            *(f'- {test.path} {test.name}: {test.reason}' for test in locked),
            'next: suite-audit scan',
        ]
        print_lines(context.std, lines)
        return ExitCode.CLEAN

    def run(self, context: CommandContext) -> ExitCode:
        if self.is_blocked_by(context.upgrade_store.load_state()):
            return context.refuse(RunInProgressError())

        project = read_project_facts(context.project_folder)
        repository = read_repository_facts(context)
        suite = context.suite_runner.run_suite() if project.can_run_suite else None
        policy = PreflightPolicy(repository=repository, project=project, suite=suite)
        issues = policy.get_preflight_issues()
        if issues or suite is None or isinstance(suite, OrchestrationError):
            print_lines(context.std, ['not ready:', *(f'- {issue}' for issue in issues)])
            return ExitCode.PROBLEMS

        return self.start_run(context, suite)
