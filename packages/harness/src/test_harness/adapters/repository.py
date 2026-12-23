"""Git access through pygit2: fix commits, the source half of a fix, scratch worktrees.

A scratch worktree starts at HEAD and, when asked, receives the working tree's uncommitted
and untracked changes, so measurements see the code and tests as they are on disk while
the real working tree is never written. libgit2 gives each worktree a branch of the same
name; leaving the context prunes the worktree and deletes that branch.
"""

import re
import shutil
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import islice
from pathlib import Path, PurePath
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING, Self

import pygit2
from pygit2.enums import ApplyLocation, FileStatus, SortMode

from test_harness.core.exception import (
    CarryChangesError,
    NotARepositoryError,
    UnknownRevisionError,
    WorktreeCreationError,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from test_harness.schemas.config import SuitePaths


@dataclass(slots=True, kw_only=True, frozen=True)
class FixCommit:
    sha: str
    short_sha: str
    subject: str

    @classmethod
    def of(cls, commit: pygit2.Commit) -> Self:
        subject = next(iter(commit.message.splitlines()), '')
        return cls(sha=str(commit.id), short_sha=commit.short_id, subject=subject)


@dataclass(slots=True, kw_only=True, frozen=True)
class Worktree:
    root: Path
    origin: Path
    repository: pygit2.Repository

    def mirror(self, path: Path) -> Path:
        return self.root.joinpath(path.resolve().relative_to(self.origin.resolve()))

    def apply_patch(self, patch: str) -> bool:
        try:
            self.repository.apply(pygit2.Diff.parse_diff(patch), ApplyLocation.WORKDIR)
        except pygit2.GitError:
            return False
        return True


@dataclass(slots=True, kw_only=True, frozen=True)
class GitRepository:
    repository: pygit2.Repository

    @classmethod
    def discover(cls, path: Path) -> Self | NotARepositoryError:
        if (location := pygit2.discover_repository(str(path))) is None:
            return NotARepositoryError(path=path)
        return cls(repository=pygit2.Repository(location))

    @property
    def workdir(self) -> Path:
        return Path(self.repository.workdir)

    def find_fix_commits(self, pattern: str, limit: int) -> list[FixCommit]:
        message = re.compile(pattern, re.IGNORECASE | re.MULTILINE)
        history = self.repository.walk(self.repository.head.target, SortMode.TIME)
        fixes = (commit for commit in history if message.search(commit.message))
        return [FixCommit.of(commit) for commit in islice(fixes, limit)]

    def resolve_commit(self, revision: str) -> FixCommit | UnknownRevisionError:
        try:
            found = self.repository.revparse_single(revision)
        except KeyError:
            return UnknownRevisionError(revision=revision)
        return FixCommit.of(found.peel(pygit2.Commit))

    def reverse_source_patch(self, fix: FixCommit, tests: SuitePaths) -> str:
        commit = self.repository.revparse_single(fix.sha).peel(pygit2.Commit)
        if not commit.parents:
            return ''
        reverse = self.repository.diff(commit, commit.parents[0])
        patches = (patch for patch in reverse if patch is not None)
        source_patches = (
            patch for patch in patches if not tests.matches(PurePath(patch.delta.new_file.path))
        )
        return ''.join(patch.text for patch in source_patches if patch.text is not None)

    @contextmanager
    def scratch_worktree(self, *, carry_working_changes: bool) -> Generator[Worktree]:
        with TemporaryDirectory(prefix='test-harness-') as scratch:
            name = Path(scratch).name
            handle = self.add_scratch_worktree(name, Path(scratch).joinpath('tree'))
            worktree = Worktree(
                root=Path(handle.path),
                origin=self.workdir,
                repository=pygit2.Repository(handle.path),
            )
            try:
                yield self.prepare(worktree, carry_working_changes=carry_working_changes)
            finally:
                handle.prune(True)  # noqa: FBT003 - pygit2's prune takes force positionally
                self.repository.branches.local.delete(name)

    def add_scratch_worktree(self, name: str, path: Path) -> pygit2.Worktree:
        try:
            return self.repository.add_worktree(name, str(path))
        except (OSError, pygit2.GitError) as error:
            if name in self.repository.branches.local:
                self.repository.branches.local.delete(name)
            raise WorktreeCreationError(reason=str(error)) from error

    def prepare(self, worktree: Worktree, *, carry_working_changes: bool) -> Worktree:
        if not carry_working_changes:
            return worktree
        changes = self.repository.diff('HEAD').patch or ''
        if changes and not worktree.apply_patch(changes):
            raise CarryChangesError(worktree=worktree.root)
        for relative in self.untracked_paths():
            target = worktree.root.joinpath(relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.workdir.joinpath(relative), target)
        return worktree

    def untracked_paths(self) -> list[str]:
        return [
            path for path, flags in self.repository.status().items() if flags & FileStatus.WT_NEW
        ]
