"""The git working tree the tools run against, found from any folder inside it.

Files changed since a revision include uncommitted and untracked ones, so a scan sees
what workers created as well as what the branch committed. Snapshots leave out the
state folder even before its .gitignore exists, since an agent may write the plan first.
"""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Self

import pygit2
from python_agent_tools_core.services.project_root import find_path_inside

from worker_orchestration.core.exception import (
    MissingPathError,
    NotARepositoryError,
    OutsideRepositoryError,
)
from worker_orchestration.schemas.snapshot import WorktreeSnapshot, describe_content
from worker_orchestration.stores.state import STATE_FOLDER_NAME, StateFolder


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

    def take_snapshot(self) -> WorktreeSnapshot:
        changed_paths = self.repository.status(untracked_files='all')
        tool_paths = PurePosixPath(STATE_FOLDER_NAME)
        commit = None if self.repository.head_is_unborn else str(self.repository.head.target)
        return WorktreeSnapshot(
            commit=commit,
            files={
                path: describe_content(self.root.joinpath(path))
                for path in changed_paths
                if not PurePosixPath(path).is_relative_to(tool_paths)
            },
        )

    def list_changed_python_files(self, base: str) -> list[Path] | MissingPathError:
        try:
            base_commit = self.repository.revparse_single(base).peel(pygit2.Commit)
        except KeyError, ValueError, pygit2.GitError:
            return MissingPathError(path=Path(base))

        diff = self.repository.diff(base_commit, None)
        committed_paths = {delta.new_file.path for delta in diff.deltas}
        new_paths = committed_paths.union(self.repository.status(untracked_files='all'))
        return sorted(
            self.root.joinpath(path)
            for path in new_paths
            if path.endswith('.py') and self.root.joinpath(path).is_file()
        )
