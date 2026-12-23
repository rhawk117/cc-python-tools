"""Command line for test-harness.

`check` reports idiom findings, `rules` prints the rule table, `mutants` credits mutant
kills to tests and `replay` re-applies past bugs. Exit codes: 0 clean, 1 error-level
findings, 2 a command could not run.
"""

import argparse
from dataclasses import dataclass
from enum import IntEnum
from itertools import chain, islice
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

from python_idioms.adapters.console import StandardIO

from test_harness.config import load_project_config
from test_harness.discovery import SuiteFiles, resolve_inside
from test_harness.exception import CarryChangesError, InvalidConfigError, NotARepositoryError
from test_harness.idioms.catalog import RuleCatalog
from test_harness.idioms.checker import IdiomChecker
from test_harness.idioms.source import SourceLoader
from test_harness.value.campaign import MutationCampaign
from test_harness.value.replay import HistoryReplay
from test_harness.value.report import CampaignReport, ReplayReport
from test_harness.value.repository import FixCommit, GitRepository
from test_harness.value.runner import PytestRunner

if TYPE_CHECKING:
    from collections.abc import Sequence

    from test_harness.config import ProjectConfig
    from test_harness.value.campaign import MutantResult

type OutputFormat = Literal['text', 'json']


class ExitCode(IntEnum):
    CLEAN = 0
    FINDINGS = 1
    CANNOT_RUN = 2


def refuse(std: StandardIO, problem: Exception) -> ExitCode:
    std.write_error(f'test-harness: {problem}')
    return ExitCode.CANNOT_RUN


@runtime_checkable
class RenderedReport(Protocol):
    def render_json(self) -> str: ...

    def render_text(self) -> str: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class CommandContext:
    root: Path
    project: ProjectConfig
    output_format: OutputFormat
    std: StandardIO

    def emit(self, report: RenderedReport) -> None:
        if self.output_format == 'json':
            self.std.write_line(report.render_json())
            return
        self.std.write_line(report.render_text())

    def refuse(self, problem: Exception) -> ExitCode:
        return refuse(self.std, problem)

    def report_progress(self, results: Sequence[MutantResult]) -> None:
        latest = results[-1].mutant.label
        self.std.write_error(f'mutant {len(results)}: {latest}')

    def open_repository(self) -> GitRepository | NotARepositoryError:
        return GitRepository.discover(self.root)

    def runner_at(self, root: Path) -> PytestRunner:
        return PytestRunner(root=root, settings=self.project.mutation)


@runtime_checkable
class Command(Protocol):
    def run(self, context: CommandContext) -> ExitCode: ...


@dataclass(slots=True, kw_only=True, frozen=True)
class CheckCommand:
    targets: Sequence[Path]

    def run(self, context: CommandContext) -> ExitCode:
        suite = SuiteFiles(root=context.root, paths=context.project.tests)
        files = suite.resolve_targets(self.targets)
        if isinstance(files, Exception):
            return context.refuse(files)
        checker = IdiomChecker(
            rules=RuleCatalog.bundled().select(context.project),
            loader=SourceLoader(root=context.root),
        )
        report = checker.check(files)
        context.emit(report)
        if report.has_errors:
            return ExitCode.FINDINGS
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class RulesCommand:
    def run(self, context: CommandContext) -> ExitCode:
        context.std.write_line(RuleCatalog.bundled().render_markdown())
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class MutantsCommand:
    source: Path
    function: str | None
    max_mutants: int | None
    tests: Sequence[str]

    def run(self, context: CommandContext) -> ExitCode:
        source = resolve_inside(context.root, self.source)
        if isinstance(source, Exception):
            return context.refuse(source)
        repository = context.open_repository()
        if isinstance(repository, NotARepositoryError):
            return context.refuse(repository)
        try:
            return self.measure_in_worktree(repository, source, context)
        except CarryChangesError as problem:
            return context.refuse(problem)

    def measure_in_worktree(
        self, repository: GitRepository, source: Path, context: CommandContext
    ) -> ExitCode:
        with repository.scratch_worktree(carry_working_changes=True) as worktree:
            campaign = MutationCampaign(
                runner=context.runner_at(worktree.mirror(context.root)),
                target=worktree.mirror(source),
                tests=tuple(self.tests),
            )
            return self.measure(campaign, context)

    def measure(self, campaign: MutationCampaign, context: CommandContext) -> ExitCode:
        baseline = campaign.run_baseline()
        if problem := baseline.get_baseline_problem(context.project.mutation):
            return context.refuse(problem)
        mutants = islice(campaign.iter_mutants(self.function), self.max_mutants)
        results: list[MutantResult] = []
        for result in campaign.iter_results(mutants):
            results.append(result)
            context.report_progress(results)
        context.emit(CampaignReport(results=results, tests=baseline.passed))
        return ExitCode.CLEAN


@dataclass(slots=True, kw_only=True, frozen=True)
class ReplayCommand:
    commits: Sequence[str]
    grep: str | None
    limit: int
    tests: Sequence[str]

    def run(self, context: CommandContext) -> ExitCode:
        repository = context.open_repository()
        if isinstance(repository, NotARepositoryError):
            return context.refuse(repository)
        named = [repository.resolve_commit(revision) for revision in self.commits]
        if unknown := next((item for item in named if isinstance(item, Exception)), None):
            return context.refuse(unknown)
        found = repository.find_fix_commits(self.grep, self.limit) if self.grep is not None else []
        commits = [item for item in named if isinstance(item, FixCommit)]
        replay = HistoryReplay(
            repository=repository,
            suite_paths=context.project.tests,
            settings=context.project.mutation,
            tests=tuple(self.tests),
        )
        try:
            results = replay.replay_commits(list(chain(commits, found)))
        except CarryChangesError as problem:
            return context.refuse(problem)
        context.emit(ReplayReport(results=results))
        return ExitCode.CLEAN


def positive_count(text: str) -> int:
    if not text.isdigit() or int(text) == 0:
        message = f'expected a positive whole number, got {text!r}'
        raise argparse.ArgumentTypeError(message)
    return int(text)


def build_shared_options() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('--root', type=Path, default=Path.cwd(), help='repository root')
    shared.add_argument('--config', type=Path, help='default: <root>/.property-tests.yaml')
    shared.add_argument('--format', dest='output_format', choices=('text', 'json'), default='text')
    return shared


def add_test_selection(parser: argparse.ArgumentParser) -> None:
    parser.add_argument('tests', nargs='+', metavar='TEST', help='pytest node ids or paths')


def build_parser() -> argparse.ArgumentParser:
    shared = build_shared_options()
    parser = argparse.ArgumentParser(
        prog='test-harness',
        description=__doc__,
        allow_abbrev=False,
        suggest_on_error=True,
    )
    commands = parser.add_subparsers(
        title='commands', dest='command_name', required=True, metavar='COMMAND'
    )
    check = commands.add_parser('check', parents=[shared], help='report idiom findings')
    check.add_argument('targets', nargs='*', type=Path, metavar='PATH')
    commands.add_parser('rules', parents=[shared], help='print the rule table')
    mutants = commands.add_parser('mutants', parents=[shared], help='credit mutant kills')
    mutants.add_argument('--source', type=Path, required=True, help='file to mutate')
    mutants.add_argument('--function', help='mutate only this function')
    mutants.add_argument('--max-mutants', type=positive_count)
    add_test_selection(mutants)
    replay = commands.add_parser('replay', parents=[shared], help='re-apply past bugs')
    replay.add_argument('--commit', dest='commits', action='append', default=[])
    replay.add_argument('--grep', help='pick fix commits whose message matches')
    replay.add_argument('--limit', type=positive_count, default=20)
    add_test_selection(replay)
    return parser


def build_command(namespace: argparse.Namespace) -> Command:
    name = namespace.command_name
    if name == 'check':
        return CheckCommand(targets=namespace.targets)

    if name == 'rules':
        return RulesCommand()

    if name == 'mutants':
        return MutantsCommand(
            source=namespace.source,
            function=namespace.function,
            max_mutants=namespace.max_mutants,
            tests=namespace.tests,
        )

    return ReplayCommand(
        commits=namespace.commits, grep=namespace.grep, limit=namespace.limit, tests=namespace.tests
    )


def main(argv: Sequence[str] | None = None, *, std: StandardIO | None = None) -> int:
    std = std or StandardIO.auto()
    namespace = build_parser().parse_args(argv)
    root = namespace.root.resolve()
    project = load_project_config(root, namespace.config)
    if isinstance(project, InvalidConfigError):
        return refuse(std, project)
    context = CommandContext(
        root=root, project=project, output_format=namespace.output_format, std=std
    )
    return build_command(namespace).run(context)
