"""The git working tree the tools run against, found from any folder inside it.

Files changed since a revision include uncommitted and untracked ones, so a scan sees
what workers created as well as what the branch committed. Snapshots leave out the
state folder even before its .gitignore exists, since an agent may write the plan first.
"""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Self

import pygit2
from pygit2.enums import DeltaStatus, DiffFind, DiffOption
from python_agent_tools_core.services.project_root import find_path_inside

from worker_orchestration.core.exception import (
    MissingBaselineCommitError,
    MissingPathError,
    NotARepositoryError,
    OutsideRepositoryError,
)
from worker_orchestration.schemas.snapshot import DELETED, WorktreeSnapshot, describe_content
from worker_orchestration.stores.state import STATE_FOLDER_NAME, StateFolder


def is_state_path(path: str) -> bool:
    return PurePosixPath(path).is_relative_to(STATE_FOLDER_NAME)


def list_committed_changes(
    repository: pygit2.Repository, base_tree: pygit2.Tree | None
) -> set[str]:
    if repository.head_is_unborn:
        return set() if base_tree is None else list_diff_paths(base_tree.diff_to_tree())

    head_tree = repository.revparse_single('HEAD').peel(pygit2.Tree)
    if base_tree is None:
        return list_diff_paths(head_tree.diff_to_tree())

    return list_diff_paths(head_tree.diff_to_tree(base_tree))


def map_renames(diff: pygit2.Diff) -> dict[str, str]:
    return {
        delta.old_file.path: delta.new_file.path
        for delta in diff.deltas
        if delta.status == DeltaStatus.RENAMED
    }


def describe_committed_content(tree: pygit2.Tree | None, path: str) -> str:
    if tree is None or path not in tree:
        return DELETED

    return str(tree[path].id)


def list_diff_paths(diff: pygit2.Diff) -> set[str]:
    return {delta.new_file.path for delta in diff.deltas}


@dataclass(slots=True, kw_only=True, frozen=True)
class GitWorkspace:
    root: Path
    repository: pygit2.Repository

    @classmethod
    def discover(cls, start: Path) -> Self | NotARepositoryError:
        repository_path = pygit2.discover_repository(str(start))
        if repository_path is None:
            return NotARepositoryError(start=start)

        repository = pygit2.Repository(repository_path)
        if repository.workdir is None:
            return NotARepositoryError(start=start)

        return cls(root=Path(repository.workdir).resolve(), repository=repository)

    @property
    def state_folder(self) -> StateFolder:
        return StateFolder.inside(self.root)

    def resolve_inside(self, path: Path) -> Path | OutsideRepositoryError | MissingPathError:
        resolved = find_path_inside(self.root, path)
        if resolved is None:
            return OutsideRepositoryError(path=path, root=self.root)

        if not resolved.exists():
            return MissingPathError(path=path)

        return resolved

    def describe_relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def list_tracked_paths(self) -> frozenset[str]:
        return frozenset(entry.path for entry in self.repository.index)

    @property
    def head_commit(self) -> str | None:
        if self.repository.head_is_unborn:
            return None

        return str(self.repository.head.target)

    def take_snapshot(self) -> WorktreeSnapshot:
        changed_paths = self.repository.status(untracked_files='all')
        return WorktreeSnapshot(
            commit=self.head_commit,
            files={
                path: describe_content(self.root.joinpath(path))
                for path in changed_paths
                if not is_state_path(path)
            },
        )

    def find_changes_since(
        self, baseline: WorktreeSnapshot
    ) -> frozenset[str] | MissingBaselineCommitError:
        base_tree = None
        if baseline.commit is not None:
            base_commit = self.repository.get(baseline.commit)
            if not isinstance(base_commit, pygit2.Commit):
                return MissingBaselineCommitError(commit=baseline.commit)

            base_tree = base_commit.tree

        current_files = self.take_snapshot().files
        committed_paths = list_committed_changes(self.repository, base_tree)
        candidate_paths = committed_paths.union(baseline.files, current_files)
        return frozenset(
            path
            for path in candidate_paths
            if not is_state_path(path)
            and (baseline.files.get(path) or describe_committed_content(base_tree, path))
            != (current_files.get(path) or describe_content(self.root.joinpath(path)))
        )

    def find_renames_since(self, commit: str) -> dict[str, str] | None:
        try:
            base_commit = self.repository.revparse_single(commit).peel(pygit2.Commit)
        except KeyError, ValueError, pygit2.GitError:
            return None

        include_untracked = (
            DiffOption.INCLUDE_UNTRACKED
            | DiffOption.RECURSE_UNTRACKED_DIRS
            | DiffOption.SHOW_UNTRACKED_CONTENT
        )
        diff = self.repository.diff(base_commit, None, flags=include_untracked)
        diff.find_similar(
            flags=DiffFind.FIND_RENAMES
            | DiffFind.FIND_FOR_UNTRACKED
            | DiffFind.FIND_RENAMES_FROM_REWRITES
        )
        return map_renames(diff)

    def list_changed_python_files(self, base: str) -> list[Path] | MissingPathError:
        try:
            base_commit = self.repository.revparse_single(base).peel(pygit2.Commit)
        except KeyError, ValueError, pygit2.GitError:
            return MissingPathError(path=Path(base))

        committed_paths = list_committed_changes(self.repository, base_commit.tree)
        new_paths = committed_paths.union(self.repository.status(untracked_files='all'))
        return sorted(
            self.root.joinpath(path)
            for path in new_paths
            if path.endswith('.py') and self.root.joinpath(path).is_file()
        )
