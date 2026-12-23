"""Git access through pygit2: fix commits, the source half of a fix, scratch worktrees.

A scratch worktree starts at HEAD and, when asked, receives the working tree's uncommitted
and untracked changes, so measurements see the code and tests as they are on disk while
the real working tree is never written. It is a repository of its own that borrows the
project's objects and copies its refs, not a linked git worktree: linking writes to the
project's `.git` folder, which a sandboxed session may not do.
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
from pygit2.enums import ApplyLocation, FileStatus, ResetMode, SortMode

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


def find_common_folder(repository: pygit2.Repository) -> Path:
    git_folder = Path(repository.path)
    link = git_folder.joinpath('commondir')
    if not link.is_file():
        return git_folder

    return git_folder.joinpath(link.read_text(encoding='utf-8').strip()).resolve()


def borrow_history(borrower: Path, lender: Path) -> None:
    objects = lender.joinpath('objects')
    alternates = borrower.joinpath('objects', 'info', 'alternates')
    alternates.write_text(f'{objects}\n', encoding='utf-8')
    shutil.copytree(lender.joinpath('refs'), borrower.joinpath('refs'), dirs_exist_ok=True)
    packed_refs = lender.joinpath('packed-refs')
    if packed_refs.is_file():
        shutil.copy2(packed_refs, borrower)


def check_out_copy(repository: pygit2.Repository, root: Path) -> pygit2.Repository:
    commit = repository.head.target
    created = pygit2.init_repository(str(root))
    borrow_history(Path(created.path), find_common_folder(repository))
    checkout = pygit2.Repository(str(root))
    checkout.set_head(commit)
    checkout.reset(commit, ResetMode.HARD)
    return checkout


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
            root = Path(scratch).joinpath('tree')
            worktree = Worktree(
                root=root, origin=self.workdir, repository=self.check_out_head(root)
            )
            yield self.prepare(worktree, carry_working_changes=carry_working_changes)

    def check_out_head(self, root: Path) -> pygit2.Repository:
        try:
            return check_out_copy(self.repository, root)
        except (KeyError, OSError, pygit2.GitError) as error:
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
