"""Find what stands between a Python project and a newer Python version. Changes no file.

packages  check that every package the project uses supports the target, and which ones
          have wheels for its free-threaded build; exits 1 when a package does not support
          it, has to be built from source or is not on the public index
settings  list every line that states a Python version; OLD marks a line that names no
          version at or above the target, which can be on purpose; exits 1 when it finds one
changes   print what the versions after --since, up to the target, removed, changed and
          added; exits 1 when the catalog does not cover one of them

Every command exits 2 when it could not run.
"""

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from python_agent_tools_core.core.exception import PythonAgentToolsError, VersionRequiredError
from python_agent_tools_core.schemas.version import PythonVersion, create_python_version
from python_agent_tools_core.services.project import (
    floor_from_requires_python,
    read_requires_python,
)
from python_agent_tools_core.services.toolchain import PYPROJECT_NAME
from python_idioms.adapters.console import StandardIO

from python_upgrade.adapters.index import JsonIndex
from python_upgrade.adapters.uv import UvResolver, find_dependency_files, read_locked_versions
from python_upgrade.core.exception import NotAnUpgradeError
from python_upgrade.schemas.changes import load_change_catalog
from python_upgrade.schemas.releases import create_target
from python_upgrade.services.changes import JumpChanges, VersionJump
from python_upgrade.services.compatibility import CompatibilityCheck
from python_upgrade.services.compatibility_report import CompatibilityReport
from python_upgrade.services.settings import find_version_settings

if TYPE_CHECKING:
    from collections.abc import Sequence

OLDEST_CHECKED = PythonVersion(text='3.9')


def require[Value](value: Value | PythonAgentToolsError) -> Value:
    if isinstance(value, PythonAgentToolsError):
        raise value

    return value


def read_project_floor(root: Path) -> PythonVersion:
    manifest = root.joinpath(PYPROJECT_NAME)
    if not manifest.is_file():
        return OLDEST_CHECKED

    declared = read_requires_python(manifest.read_text('utf-8'))
    if isinstance(declared, VersionRequiredError):
        return OLDEST_CHECKED

    floor = floor_from_requires_python(declared)
    return OLDEST_CHECKED if isinstance(floor, VersionRequiredError) else floor


@dataclass(slots=True, kw_only=True, frozen=True)
class UpgradeCommands:
    root: Path
    target: PythonVersion
    streams: StandardIO

    def run_packages(self, platforms: Sequence[str], index: JsonIndex) -> int:
        resolver = UvResolver(files=require(find_dependency_files(self.root)))
        check = CompatibilityCheck(
            resolver=resolver, index=index, locked_versions=read_locked_versions(self.root)
        )
        target = create_target(self.target, platforms)
        packages = check.check(target)
        if isinstance(packages, PythonAgentToolsError):
            self.streams.write_line(str(packages))
            return self.write_blocked(check.find_highest_allowed(target, self.floor))

        report = CompatibilityReport(packages=packages, target=target)
        self.streams.write_line(report.render())
        if report.is_blocked:
            return self.write_blocked(check.find_highest_allowed(target, self.floor))

        if not report.is_supported:
            self.write_verdict('OPEN', 'no package forbids it, but see the lists above')
            return 1

        self.write_verdict('SUPPORTED', f'all {len(packages)} packages')
        return 0

    @property
    def floor(self) -> PythonVersion:
        return read_project_floor(self.root)

    def write_verdict(self, verdict: str, detail: str) -> None:
        self.streams.write_line(f'\n{verdict} on {self.target.text}: {detail}')

    def write_blocked(self, highest: PythonVersion | None) -> int:
        reachable = highest.text if highest else f'none from {self.floor.text} up'
        self.write_verdict('BLOCKED', f'the highest version every package allows is {reachable}')
        return 1

    def run_settings(self) -> int:
        settings = list(find_version_settings(self.root))
        for setting in settings:
            self.streams.write_line(setting.describe(self.target))

        behind = sum(setting.is_behind(self.target) for setting in settings)
        self.streams.write_line(f'{behind} of {len(settings)} are behind {self.target.text}')
        return int(behind > 0)

    def run_changes(self, since: PythonVersion) -> int:
        jump = VersionJump(since=since, target=self.target)
        if not jump.is_upgrade:
            raise NotAnUpgradeError(since=since.text, target=self.target.text)

        changes = JumpChanges(jump=jump, catalog=require(load_change_catalog()))
        for block in changes.render():
            self.streams.write_line(block)

        return int(bool(changes.uncovered))


def create_parser() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument('target', help='the Python version to move to, such as 3.15')
    shared.add_argument('--root', type=Path, default=Path.cwd(), help='the project folder')
    parser = argparse.ArgumentParser(
        prog='python-upgrade',
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest='command', required=True)
    packages = commands.add_parser('packages', parents=[shared], help='check every package')
    packages.add_argument(
        '--platform',
        action='append',
        default=[],
        metavar='TAG',
        help='a wheel platform tag to check instead of this machine, such as win_amd64',
    )
    packages.add_argument('--index', default=JsonIndex().url, help='JSON API of the public index')
    commands.add_parser('settings', parents=[shared], help='list stated Python versions')
    changes = commands.add_parser('changes', parents=[shared], help='print version changes')
    changes.add_argument('--since', required=True, help="the project's old minimum, such as 3.12")
    return parser


def run_command(arguments: argparse.Namespace, streams: StandardIO) -> int:
    commands = UpgradeCommands(
        root=arguments.root.resolve(),
        target=require(create_python_version(arguments.target)),
        streams=streams,
    )
    if arguments.command == 'packages':
        return commands.run_packages(arguments.platform, JsonIndex(url=arguments.index))

    if arguments.command == 'settings':
        return commands.run_settings()

    return commands.run_changes(require(create_python_version(arguments.since)))


def main(argv: Sequence[str] | None = None, *, streams: StandardIO | None = None) -> int:
    streams = streams or StandardIO.auto()
    arguments = create_parser().parse_args(argv)
    try:
        exit_code = run_command(arguments, streams)
    except PythonAgentToolsError as error:
        streams.write_error(f'python-upgrade: {error}')
        return 2

    return exit_code
