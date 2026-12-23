"""Find every line of a project that states a Python version."""

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from python_agent_tools_core.services.gitignore import ProjectWalker

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path, PurePath

    from python_agent_tools_core.schemas.version import PythonVersion

UNCHECKED_FOLDERS = ('.git/', '.venv/', '__pycache__/')
VERSION = re.compile(r'(?<![\d.])3\.(\d{1,2})(?!\d)|\b(?:py|cp|python)3(\d{1,2})t?\b')
VERSION_CHECK = re.compile(r'version_info\s*(?:>=|<=|<|>|==)\s*\(\s*3\s*,\s*(\d{1,2})')


@dataclass(slots=True, kw_only=True, frozen=True)
class SettingRule:
    files: tuple[str, ...]
    line: re.Pattern[str]

    def covers(self, path: PurePath) -> bool:
        return any(map(path.full_match, self.files))


ANY_LINE = re.compile('')
RULES = (
    SettingRule(
        files=(
            '**/.python-version',
            '**/.python-versions',
            '**/.tool-versions',
            '**/runtime.txt',
            '**/tox.ini',
        ),
        line=ANY_LINE,
    ),
    SettingRule(
        files=(
            '**/pyproject.toml',
            '**/*ruff.toml',
            '**/ty.toml',
            '**/uv.toml',
            '**/mise.toml',
            '**/setup.cfg',
            '**/setup.py',
            '**/mypy.ini',
            '**/.mypy.ini',
            '**/pyrightconfig.json',
            '**/noxfile.py',
            '**/environment*.y*ml',
            '**/.pre-commit-config.yaml',
        ),
        line=re.compile(r'python|target-version|\bpy3\d|envlist|cibuildwheel|cp3\d', re.IGNORECASE),
    ),
    SettingRule(
        files=(
            '**/.github/**/*.y*ml',
            '**/.gitlab-ci*.y*ml',
            '**/.circleci/*.y*ml',
            '**/azure-pipelines*.y*ml',
            '**/.readthedocs.y*ml',
            '**/*compose*.y*ml',
        ),
        line=re.compile(r'python|\bpy3\d|cp3\d|^\s*-\s*["\']?3\.\d+t?["\']?\s*$', re.IGNORECASE),
    ),
    SettingRule(
        files=('**/*Dockerfile*', '**/*Containerfile*', '**/Makefile', '**/justfile', '**/*.sh'),
        line=re.compile('python', re.IGNORECASE),
    ),
    SettingRule(
        files=('**/README*', '**/CONTRIBUTING*', '**/CLAUDE.md', '**/AGENTS.md'),
        line=re.compile('python', re.IGNORECASE),
    ),
    SettingRule(files=('**/*.py',), line=re.compile(r'^#\s*requires-python|^#!.*python3\.')),
)


@dataclass(slots=True, kw_only=True, frozen=True)
class VersionSetting:
    path: PurePath
    line: int
    text: str
    minors: tuple[int, ...]

    def is_behind(self, target: PythonVersion) -> bool:
        return max(self.minors) < target.minor

    def describe(self, target: PythonVersion) -> str:
        mark = 'OLD' if self.is_behind(target) else 'ok '
        return f'{mark} {self.path}:{self.line}: {self.text}'


def read_lines(path: Path) -> list[str]:
    try:
        return path.read_text('utf-8').splitlines()
    except OSError, UnicodeDecodeError:
        return []


@dataclass(slots=True, kw_only=True, frozen=True)
class VersionReader:
    path: PurePath
    rules: tuple[SettingRule, ...]

    def read_minors(self, text: str) -> tuple[int, ...]:
        if self.path.suffix == '.py' and (checked := VERSION_CHECK.findall(text)):
            return tuple(map(int, checked))

        if not any(rule.line.search(text) for rule in self.rules):
            return ()

        return tuple(int(dotted or joined) for dotted, joined in VERSION.findall(text))

    def find_settings(self, lines: list[str]) -> Iterator[VersionSetting]:
        for line, text in enumerate(lines, start=1):
            if minors := self.read_minors(text):
                yield VersionSetting(path=self.path, line=line, text=text.strip(), minors=minors)


def find_version_settings(root: Path) -> Iterator[VersionSetting]:
    walker = ProjectWalker(root=root, default_patterns=UNCHECKED_FOLDERS)
    for file in sorted(walker.iter_files(root)):
        path = file.relative_to(root)
        if rules := tuple(rule for rule in RULES if rule.covers(path)):
            reader = VersionReader(path=path, rules=rules)
            yield from reader.find_settings(read_lines(file))
