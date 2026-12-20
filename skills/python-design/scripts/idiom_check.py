# /// script
# requires-python = ">=3.14"
# dependencies = ["msgspec>=0.19", "pyyaml>=6.0"]
# ///
"""Find hand-rolled Python that a stdlib idiom or a house convention already names.

Rules live in idioms.yaml beside this script. A pattern is Python code: $NAME
matches one expression, a lone statement, or an identifier; a repeated $NAME must
match the same code; $$NAME ending a list matches the rest of it, and as a def or
lambda parameter matches every parameter. Literals, attribute names and keywords
written out must match exactly, in order.

check     report findings as text, JSON or Markdown; exits 1 when it finds any
verify    test every rule against its examples, diff the reference table, and
          run check over this skill's own scripts and templates; exits 1 on any
          issue
table     print the reference table as Markdown

Every command exits 2 when the rules file or one of its patterns is invalid.
"""

import argparse
import ast
import difflib
import sys
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
from typing import TYPE_CHECKING, Self, TextIO

from idiomatic.domain import load_catalog
from idiomatic.errors import (
    IdiomCheckError,
    SelfCheckFindingError,
    StaleReferenceError,
)
from idiomatic.matching import IdiomIndex
from idiomatic.policy import IdiomRulePolicy, create_rule_policy
from idiomatic.reference import render_reference_table
from idiomatic.reports import (
    ReportFormat,
    create_report_writers,
    create_syntax_error_report,
)

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from idiomatic.domain import IdiomCatalog
    from idiomatic.reports import (
        FindingReport,
        ReportWriter,
    )

SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RULES_PATH = SKILL_ROOT.joinpath('scripts', 'idioms.yaml')
DEFAULT_REFERENCE_PATH = SKILL_ROOT.joinpath('references', 'idioms.md')
SKILL_SOURCE_PATHS = (SKILL_ROOT.joinpath('scripts'), SKILL_ROOT.joinpath('assets'))
IGNORED_PATH_PATTERNS = ('**/.*', '**/.*/**', '**/__pycache__/**')


def is_ignored_path(source_path: Path, root: Path) -> bool:
    relative_path = source_path.relative_to(root)
    return any(map(relative_path.full_match, IGNORED_PATH_PATTERNS))


def read_lines(path: Path) -> list[str]:
    return path.read_text('utf-8').splitlines(keepends=True) if path.is_file() else []


def create_self_check_error(report: FindingReport) -> SelfCheckFindingError:
    return SelfCheckFindingError(location=report.location, rule_name=report.rule)


def find_python_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]

    return sorted(found for found in path.rglob('*.py') if not is_ignored_path(found, path))


@dataclass(slots=True, kw_only=True, frozen=True)
class StandardStreams:
    stdout: TextIO
    stderr: TextIO

    @classmethod
    def auto(cls) -> Self:
        return cls(stdout=sys.stdout, stderr=sys.stderr)

    def write_output(self, text: str) -> None:
        self.stdout.write(text)

    def write_error(self, text: str) -> None:
        self.stderr.write(text)


@dataclass(slots=True, kw_only=True, frozen=True)
class CatalogPaths:
    rules_path: Path = DEFAULT_RULES_PATH
    reference_path: Path = DEFAULT_REFERENCE_PATH
    skill_source_paths: tuple[Path, ...] = SKILL_SOURCE_PATHS


@dataclass(slots=True, kw_only=True, frozen=True)
class IdiomChecker:
    catalog: IdiomCatalog
    catalog_paths: CatalogPaths
    idiom_index: IdiomIndex
    streams: StandardStreams
    report_writers: dict[ReportFormat, ReportWriter] = field(default_factory=create_report_writers)

    def check_source_path(self, source_path: Path) -> list[FindingReport]:
        source_text = source_path.read_text('utf-8')
        try:
            tree = ast.parse(source_text, filename=source_path)
        except SyntaxError as error:
            return [create_syntax_error_report(source_path, error)]

        findings = self.idiom_index.find_findings(tree)
        return [finding.create_report(source_path, source_text) for finding in findings]

    def find_reports(self, paths: Iterable[Path]) -> list[FindingReport]:
        source_paths = chain.from_iterable(map(find_python_files, paths))
        return list(chain.from_iterable(map(self.check_source_path, source_paths)))

    def get_reference_problem(self) -> StaleReferenceError | None:
        reference_path = self.catalog_paths.reference_path
        expected_lines = render_reference_table(self.catalog).splitlines(keepends=True)
        current_lines = read_lines(reference_path)
        difference = ''.join(
            difflib.unified_diff(
                current_lines,
                expected_lines,
                fromfile=str(reference_path),
                tofile='table command output',
            )
        )
        if not difference:
            return None

        return StaleReferenceError(path=reference_path, difference=difference)

    def find_self_check_errors(self) -> list[SelfCheckFindingError]:
        reports = self.find_reports(self.catalog_paths.skill_source_paths)
        return [create_self_check_error(report) for report in reports]

    def run_check(self, paths: Sequence[Path], report_format: ReportFormat) -> int:
        reports = self.find_reports(paths)
        report_writer = self.report_writers[report_format]
        self.streams.write_output(report_writer.render_reports(reports))
        return 1 if reports else 0

    def run_verify(self) -> int:
        rule_policies = map(create_rule_policy, self.catalog.rules)
        rule_issues = chain.from_iterable(map(IdiomRulePolicy.get_rule_issues, rule_policies))
        self_check_errors = self.find_self_check_errors()
        issues: list[IdiomCheckError] = list(chain(rule_issues, self_check_errors))
        if reference_problem := self.get_reference_problem():
            issues.append(reference_problem)

        self.streams.write_error(''.join(f'{issue}\n' for issue in issues))
        self.streams.write_output(f'rules: {len(self.catalog.rules)}\tissues: {len(issues)}\n')
        return 1 if issues else 0

    def run_table(self) -> int:
        self.streams.write_output(render_reference_table(self.catalog))
        return 0


def create_parser(catalog_paths: CatalogPaths) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='idiom_check',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--rules', type=Path, default=catalog_paths.rules_path)
    parser.add_argument('--reference', type=Path, default=catalog_paths.reference_path)
    commands = parser.add_subparsers(dest='command', required=True)
    check_parser = commands.add_parser('check', help='report idioms in files or folders')
    check_parser.add_argument('paths', type=Path, nargs='+')
    check_parser.add_argument(
        '--format',
        type=ReportFormat,
        choices=list(ReportFormat),
        default=ReportFormat.TEXT,
    )
    commands.add_parser('verify', help='test every rule and the reference table')
    commands.add_parser('table', help='print the reference table as Markdown')
    return parser


def create_idiom_checker(arguments: argparse.Namespace, streams: StandardStreams) -> IdiomChecker:
    catalog_paths = CatalogPaths(rules_path=arguments.rules, reference_path=arguments.reference)
    catalog = load_catalog(catalog_paths.rules_path)
    idiom_index = IdiomIndex().mount(catalog.rules)
    return IdiomChecker(
        catalog=catalog,
        catalog_paths=catalog_paths,
        idiom_index=idiom_index,
        streams=streams,
    )


def run_command(arguments: argparse.Namespace, streams: StandardStreams) -> int:
    idiom_checker = create_idiom_checker(arguments, streams)
    if arguments.command == 'table':
        return idiom_checker.run_table()

    if arguments.command == 'verify':
        return idiom_checker.run_verify()

    return idiom_checker.run_check(arguments.paths, arguments.format)


def main(argv: Sequence[str] | None = None, *, streams: StandardStreams | None = None) -> int:
    streams = streams or StandardStreams.auto()
    arguments = create_parser(CatalogPaths()).parse_args(argv)
    try:
        exit_code = run_command(arguments, streams)
    except IdiomCheckError as error:
        streams.write_error(f'{error}\n')
        return 2

    return exit_code


if __name__ == '__main__':
    raise SystemExit(main())
