"""Test files as the repository's fix commits changed them, read from git history.

A fix commit is one whose subject starts with `fix`. Merges are skipped, because the
commits they bring in are walked on their own, and so is a commit without a parent.
"""

import re
from dataclasses import dataclass
from itertools import islice
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

import pygit2
from pygit2.enums import SortMode

if TYPE_CHECKING:
    from collections.abc import Iterator

    from test_harness.schemas.config import SuitePaths

FIX_SUBJECT = re.compile(r'fix\b', re.IGNORECASE)


@dataclass(slots=True, kw_only=True, frozen=True)
class FixedFile:
    path: str
    subject: str
    before: str
    after: str


def read_subject(commit: pygit2.Commit) -> str:
    return next(iter(commit.message.splitlines()), '')


def is_fix(commit: pygit2.Commit) -> bool:
    return len(commit.parents) == 1 and FIX_SUBJECT.match(read_subject(commit)) is not None


def read_text(tree: pygit2.Tree, path: str) -> str:
    if path not in tree:
        return ''

    entry = tree[path]
    if not isinstance(entry, pygit2.Blob):
        return ''

    return entry.data.decode(errors='replace')


@dataclass(slots=True, kw_only=True, frozen=True)
class FixHistory:
    repository: pygit2.Repository
    test_globs: SuitePaths
    commit_limit: int = 2000

    def iter_fix_commits(self) -> Iterator[pygit2.Commit]:
        if self.repository.head_is_unborn:
            return iter(())

        history = self.repository.walk(self.repository.head.target, SortMode.TIME)
        return filter(is_fix, islice(history, self.commit_limit))

    def read_fixed_files(self, commit: pygit2.Commit) -> Iterator[FixedFile]:
        [parent] = commit.parents
        diff = self.repository.diff(parent, commit)
        diff.find_similar()
        yield from (
            FixedFile(
                path=delta.new_file.path,
                subject=read_subject(commit),
                before=read_text(parent.tree, delta.old_file.path),
                after=read_text(commit.tree, delta.new_file.path),
            )
            for delta in diff.deltas
            if self.test_globs.matches(PurePosixPath(delta.new_file.path))
        )

    def list_fixed_files(self) -> list[FixedFile]:
        return [
            fixed for commit in self.iter_fix_commits() for fixed in self.read_fixed_files(commit)
        ]
