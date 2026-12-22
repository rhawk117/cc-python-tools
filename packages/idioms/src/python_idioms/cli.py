"""Find hand-rolled Python that a stdlib idiom or a house convention already names.

Rules ship with the python-idioms package as assets/idioms.yaml. A pattern is Python code:
$NAME matches one expression, a lone statement, or an identifier; a repeated $NAME
must match the same code; $$NAME ending a list matches the rest of it, and as a def
or lambda parameter matches every parameter. Literals, attribute names and keywords
written out must match exactly, in order.

check     report findings as text, JSON or Markdown; exits 1 when it finds any
verify    test every rule against its examples, diff the reference table, and run
          check over the checker's own code and the skill's templates; exits 1 on
          any issue
table     print the reference table as Markdown

Every command exits 2 when the rules file or one of its patterns is invalid.
"""

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Self, TextIO, get_args

from python_idioms.checker import CatalogVerification, IdiomChecker
from python_idioms.errors import IdiomCheckError
from python_idioms.reference import render_reference_table
from python_idioms.reports import ReportFormat, create_report_writers

if TYPE_CHECKING:
    from collections.abc import Sequence

    from python_idioms.reports import ReportWriter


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
class PluginLayout:
    plugin_root: Path

    @property
    def reference_path(self) -> Path:
        return self.plugin_root.joinpath(
            'skills', 'agents', 'tasteful-python', 'references', 'idioms.md'
        )

    @property
    def self_check_paths(self) -> tuple[Path, ...]:
        return (
            self.plugin_root.joinpath('packages', 'idioms', 'src'),
            self.plugin_root.joinpath('skills', 'agents', 'tasteful-python', 'assets'),
        )


@dataclass(slots=True, kw_only=True, frozen=True)
class IdiomCommands:
    idiom_checker: IdiomChecker
    plugin_layout: PluginLayout
    streams: StandardStreams
    report_writers: dict[ReportFormat, ReportWriter] = field(default_factory=create_report_writers)

    def run_check(self, paths: Sequence[Path], report_format: ReportFormat) -> int:
        reports = self.idiom_checker.find_reports(paths)
        report_writer = self.report_writers[report_format]
        self.streams.write_output(report_writer.render_reports(reports))
        if reports:
            return 1

        return 0

    def run_verify(self, reference_path: Path) -> int:
        verification = CatalogVerification(
            idiom_checker=self.idiom_checker,
            reference_path=reference_path,
            self_check_paths=self.plugin_layout.self_check_paths,
        )
        issues = verification.get_catalog_issues()
        self.streams.write_error(''.join(f'{issue}\n' for issue in issues))
        rule_count = len(self.idiom_checker.catalog.rules)
        self.streams.write_output(f'rules: {rule_count}\tissues: {len(issues)}\n')
        if issues:
            return 1

        return 0

    def run_table(self) -> int:
        self.streams.write_output(render_reference_table(self.idiom_checker.catalog))
        return 0


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='idiom-check',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument('--plugin-root', type=Path, default=Path.cwd())
    parser.add_argument('--rules', type=Path, help='default: the bundled catalog')
    parser.add_argument('--reference', type=Path)
    commands = parser.add_subparsers(dest='command', required=True)
    check_parser = commands.add_parser('check', help='report idioms in files or folders')
    check_parser.add_argument('paths', type=Path, nargs='+')
    check_parser.add_argument(
        '--format',
        choices=get_args(ReportFormat.__value__),
        default='text',
    )
    commands.add_parser('verify', help='test every rule and the reference table')
    commands.add_parser('table', help='print the reference table as Markdown')
    return parser


def run_command(arguments: argparse.Namespace, streams: StandardStreams) -> int:
    plugin_layout = PluginLayout(plugin_root=arguments.plugin_root)
    idiom_commands = IdiomCommands(
        idiom_checker=IdiomChecker.from_rules(arguments.rules),
        plugin_layout=plugin_layout,
        streams=streams,
    )
    if arguments.command == 'table':
        return idiom_commands.run_table()

    if arguments.command == 'verify':
        reference_path = arguments.reference or plugin_layout.reference_path
        return idiom_commands.run_verify(reference_path)

    return idiom_commands.run_check(arguments.paths, arguments.format)


def main(argv: Sequence[str] | None = None, *, streams: StandardStreams | None = None) -> int:
    streams = streams or StandardStreams.auto()
    arguments = create_parser().parse_args(argv)
    try:
        exit_code = run_command(arguments, streams)
    except IdiomCheckError as error:
        streams.write_error(f'{error}\n')
        return 2

    return exit_code
