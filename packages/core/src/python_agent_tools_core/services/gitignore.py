"""Walks a project's files, skipping what its .gitignore files ignore.

A pattern without a slash is matched with fnmatch against a name at any depth. A pattern with
one is matched against the path below the folder that holds its .gitignore. As in git, the last
matching pattern decides, a deeper .gitignore outranks a shallower one, and nothing below an
ignored folder is visited. A start folder that is itself ignored was named on purpose, so the
rules above it are dropped.
"""

import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from glob import escape
from itertools import accumulate
from typing import TYPE_CHECKING, Self

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator
    from pathlib import Path

GITIGNORE_NAME = '.gitignore'
DEFAULT_IGNORE_PATTERNS = ('.*/', '__pycache__/')
TRAILING_SPACES = re.compile(r'(?<!\\) +$')
GIT_ONLY_SYNTAX = re.compile(r'\\(?P<escaped>.)|\[\^')


def translate_syntax(found: re.Match[str]) -> str:
    if escaped := found['escaped']:
        return escape(escaped)

    return '[!'


def strip_markers(pattern: str) -> str:
    return pattern.removeprefix('!').removesuffix('/')


@dataclass(slots=True, kw_only=True, frozen=True)
class IgnoreRule:
    folder: Path
    pattern: str
    glob: str

    @property
    def is_negated(self) -> bool:
        return self.pattern.startswith('!')

    @property
    def folders_only(self) -> bool:
        return self.pattern.endswith('/')

    @property
    def is_anchored(self) -> bool:
        return '/' in strip_markers(self.pattern)

    def matches(self, path: Path, *, is_folder: bool) -> bool:
        if self.folders_only and not is_folder:
            return False

        if not self.is_anchored:
            return fnmatchcase(path.name, self.glob)

        return path.relative_to(self.folder).full_match(self.glob, case_sensitive=True)


@dataclass(slots=True, kw_only=True, frozen=True)
class IgnoreRules:
    rules: tuple[IgnoreRule, ...] = ()

    def extend(self, rules: Iterable[IgnoreRule]) -> Self:
        return type(self)(rules=(*self.rules, *rules))

    def ignores(self, path: Path, *, is_folder: bool) -> bool:
        matching = (
            rule for rule in reversed(self.rules) if rule.matches(path, is_folder=is_folder)
        )
        deciding = next(matching, None)
        return deciding is not None and not deciding.is_negated


def parse_ignore_rule(folder: Path, line: str) -> IgnoreRule | None:
    pattern = TRAILING_SPACES.sub('', line)
    body = strip_markers(pattern)
    if not body or pattern.startswith('#'):
        return None

    glob = GIT_ONLY_SYNTAX.sub(translate_syntax, body.removeprefix('/'))
    return IgnoreRule(folder=folder, pattern=pattern, glob=glob)


def parse_ignore_rules(folder: Path, lines: Iterable[str]) -> Iterator[IgnoreRule]:
    parsed = (parse_ignore_rule(folder, line) for line in lines)
    return (rule for rule in parsed if rule is not None)


def read_ignore_rules(folder: Path) -> Iterator[IgnoreRule]:
    try:
        text = folder.joinpath(GITIGNORE_NAME).read_text('utf-8-sig', errors='surrogateescape')
    except OSError:
        return iter(())

    return parse_ignore_rules(folder, text.split('\n'))


def find_repository_top(root: Path) -> Path:
    folders = (root, *root.parents)
    return next((folder for folder in folders if folder.joinpath('.git').exists()), root)


def read_inherited_rules(top: Path, start: Path) -> IgnoreRules:
    lineage = [folder for folder in reversed((start, *start.parents)) if folder.is_relative_to(top)]
    rules_read = map(read_ignore_rules, lineage)
    levels = list(accumulate(rules_read, IgnoreRules.extend, initial=IgnoreRules()))
    is_ignored = any(
        rules.ignores(folder, is_folder=True)
        for rules, folder in zip(levels, lineage, strict=False)
    )
    if is_ignored:
        return IgnoreRules()

    return levels[-2]


@dataclass(slots=True, kw_only=True, frozen=True)
class ProjectWalker:
    root: Path
    default_patterns: tuple[str, ...] = DEFAULT_IGNORE_PATTERNS

    def read_rules_above(self, start: Path) -> IgnoreRules:
        top = find_repository_top(self.root)
        defaults = IgnoreRules().extend(parse_ignore_rules(top, self.default_patterns))
        inherited = read_inherited_rules(top, start)
        return defaults.extend(inherited.rules)

    def read_rules_in(self, folder: Path) -> IgnoreRules:
        return self.read_rules_above(folder).extend(read_ignore_rules(folder))

    def iter_files(self, start: Path) -> Iterator[Path]:
        rules_above = {start: self.read_rules_above(start)}
        for folder, folder_names, file_names in start.walk():
            rules = rules_above.pop(folder).extend(read_ignore_rules(folder))
            folder_names[:] = [
                name
                for name in folder_names
                if not rules.ignores(folder.joinpath(name), is_folder=True)
            ]
            rules_above.update(dict.fromkeys(map(folder.joinpath, folder_names), rules))
            files = map(folder.joinpath, file_names)
            yield from (file for file in files if not rules.ignores(file, is_folder=False))
