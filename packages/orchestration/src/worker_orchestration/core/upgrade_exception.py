"""Failures of an upgrade run: what blocks its start, its plan and its end."""

from typing import TYPE_CHECKING

from worker_orchestration.core.exception import OrchestrationError

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

LISTED_NAMES = 10


def list_names(names: Iterable[str]) -> str:
    ordered = sorted(names)
    shown = ', '.join(ordered[:LISTED_NAMES])
    hidden = len(ordered) - LISTED_NAMES
    if hidden <= 0:
        return shown

    return f'{shown} and {hidden} more'


class NoUvProjectError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('this is not a uv project; run `uv lock` to create uv.lock')


class NoPytestError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('pytest is not a dependency; run `uv add --dev pytest`')


class NoHypothesisError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__(
            'Hypothesis is not installed: no dependency names it; run `uv add --dev hypothesis`'
        )


class NoTestFilesError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('no test files were found; check `tests.include` in .property-tests.yaml')


class NoCommitError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('the repository has no commit; workers start from one, so commit first')


class UncommittedChangesError(OrchestrationError):
    def __init__(self, *, paths: Iterable[str]) -> None:
        self.paths = tuple(sorted(paths))
        super().__init__(
            f'uncommitted changes, which workers would not see: {list_names(self.paths)}; '
            'commit or stash them'
        )


class WorktreesNotIgnoredError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__(
            '.claude/worktrees/ is not ignored; add `/.claude/worktrees/` to .gitignore'
        )


class FailingSuiteError(OrchestrationError):
    def __init__(self, *, tests: Iterable[str]) -> None:
        self.tests = tuple(sorted(tests))
        super().__init__(
            f'{len(self.tests)} test(s) fail: {list_names(self.tests)}; fix them first'
        )


class SuiteDidNotRunError(OrchestrationError):
    def __init__(self, *, output: str) -> None:
        self.output = output
        super().__init__(f'pytest ran no tests to the end: {output}')


class RunInProgressError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__(
            'an upgrade is already in progress; `suite-audit status` prints its next step, '
            'and `suite-audit preflight --fresh` drops it and starts over'
        )


class LockedTestError(OrchestrationError):
    def __init__(self, *, path: str, names: Iterable[str]) -> None:
        self.path = path
        self.names = tuple(sorted(names))
        super().__init__(f'{path}: {list_names(self.names)} pins a fixed bug and stays as it is')


class UnknownReaderError(OrchestrationError):
    def __init__(self, *, numbers: Iterable[int]) -> None:
        self.numbers = tuple(sorted(numbers))
        super().__init__(f'no such reader: {", ".join(map(str, self.numbers))}')


class UnknownSubjectError(OrchestrationError):
    def __init__(self, *, path: str, names: Iterable[str], known: Iterable[str]) -> None:
        self.path = path
        self.names = tuple(sorted(names))
        super().__init__(
            f'{path} does not define {list_names(self.names)}; it defines {list_names(known)}'
        )


class UnreadableFileError(OrchestrationError):
    def __init__(self, *, path: str) -> None:
        self.path = path
        super().__init__(f'{path} is missing or does not parse')


class WaitingReadersError(OrchestrationError):
    def __init__(self, *, numbers: Iterable[int]) -> None:
        self.numbers = tuple(sorted(numbers))
        super().__init__(
            f'{len(self.numbers)} reader(s) have not answered; '
            '`suite-audit triage` lists what is left to send'
        )


class TriageNotStartedError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('no readers have been sent yet; run `suite-audit triage` first')


class UnmeasuredModulesError(OrchestrationError):
    def __init__(self, *, modules: Iterable[str]) -> None:
        self.modules = tuple(sorted(modules))
        super().__init__(
            f'the picks change tests of {len(self.modules)} module(s) nobody measured, so a lost '
            f'check would go unnoticed: {list_names(self.modules)}; run `suite-audit measure`'
        )


class UnplannedRunError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('this run has no plan yet; run `suite-audit plan --pick EXPR` first')


class UnreadyPlanError(OrchestrationError):
    def __init__(self, *, issues: Sequence[Exception]) -> None:
        self.issues = tuple(issues)
        listed = '\n'.join(f'- {issue}' for issue in self.issues)
        super().__init__(f'the plan is not ready to approve:\n{listed}')


class UnapprovedPlanError(OrchestrationError):
    def __init__(self) -> None:
        super().__init__('the plan is not approved; ask the user, then run `suite-audit approve`')
