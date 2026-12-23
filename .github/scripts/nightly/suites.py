"""Report sections for the two pytest runs: totals, failing tests and how to rerun each one."""

import html
import shlex
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pytest_ci import code_fence_for, read_junit_report

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from pytest_ci import JunitReport, Problem


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteLimits:
    detailed_problems: int = 12
    listed_problems: int = 60
    traceback_characters: int = 2_500
    minimum_fence_length: int = 3


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteJob:
    title: str
    artifact: str
    result: str
    rerun: str

    def describe_rerun(self, node_id: str) -> str:
        return self.rerun.format(test=shlex.quote(node_id))


def locate_test(root: Path, test_id: str) -> str:
    classname, _, name = test_id.partition('::')
    parts = classname.split('.')
    modules = (
        (root.joinpath(*parts[:size]).with_suffix('.py'), parts[size:])
        for size in range(len(parts), 0, -1)
    )
    located = next(((path, rest) for path, rest in modules if path.is_file()), None)
    if located is None:
        return test_id
    path, classes = located
    return '::'.join((path.relative_to(root).as_posix(), *classes, name))


@dataclass(slots=True, kw_only=True, frozen=True)
class SuiteOutcome:
    job: SuiteJob
    root: Path
    report: JunitReport | None
    limits: SuiteLimits = field(default_factory=SuiteLimits)

    @property
    def problems(self) -> Sequence[Problem]:
        if self.report is None:
            return ()
        return self.report.problems

    @property
    def needs_attention(self) -> bool:
        return bool(self.problems) or self.job.result != 'success'

    @property
    def fingerprints(self) -> Sequence[str]:
        failing = [f'{self.job.title}: {problem.test_id}' for problem in self.problems]
        if self.needs_attention and not failing:
            return (f'{self.job.title}: {self.job.result}',)
        return failing

    @property
    def status(self) -> str:
        if self.report is None:
            return f'no test report, the job ended as `{self.job.result}`'
        totals = self.report.totals
        counts = f'{totals.passed} passed, {totals.failures} failed, {totals.errors} errored'
        if self.needs_attention and not self.problems:
            return f'{counts}, but the job ended as `{self.job.result}`'
        return counts

    def render(self) -> str:
        if not self.problems:
            return ''
        detailed = self.problems[: self.limits.detailed_problems]
        listed = self.problems[self.limits.detailed_problems :]
        sections = [f'## {self.job.title}', *map(self.render_problem, detailed)]
        if listed:
            sections.append(self.render_listed(listed))
        return '\n\n'.join(sections)

    def render_problem(self, problem: Problem) -> str:
        node_id = locate_test(self.root, problem.test_id)
        details = problem.details[-self.limits.traceback_characters :]
        fence = code_fence_for(details, self.limits.minimum_fence_length)
        summary = f'<code>{html.escape(node_id)}</code>'
        return '\n'.join((
            f'<details><summary>{summary}</summary>',
            '',
            '```sh',
            self.job.describe_rerun(node_id),
            '```',
            '',
            f'{fence}text',
            details,
            fence,
            '',
            '</details>',
        ))

    def render_listed(self, problems: Sequence[Problem]) -> str:
        shown = problems[: self.limits.listed_problems]
        lines = [f'{len(problems)} more without tracebacks:', '']
        lines.extend(f'- `{locate_test(self.root, problem.test_id)}`' for problem in shown)
        if hidden := len(problems) - len(shown):
            lines.append(f'- and {hidden} more, see the run')
        return '\n'.join(lines)


def load_suite(job: SuiteJob, artifacts: Path, root: Path) -> SuiteOutcome:
    path = artifacts.joinpath(job.artifact, 'junit.xml')
    report = read_junit_report(path) if path.is_file() else None
    return SuiteOutcome(job=job, root=root, report=report)
