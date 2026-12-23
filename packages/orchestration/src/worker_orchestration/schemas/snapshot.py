"""What the working tree holds relative to HEAD, and what changed between two looks.

A snapshot maps each path git reports as changed or untracked to the blob id of its
content, or to `deleted`. A path absent from a snapshot matches HEAD, so comparing two
snapshots finds edits to files that were already dirty as well as files that became
dirty or were restored. `commit` names the HEAD the snapshot was taken on, and is None in
a repository with no commit yet.
"""

from typing import TYPE_CHECKING

import msgspec
import pygit2

from worker_orchestration.schemas.base import FrozenStruct

if TYPE_CHECKING:
    from pathlib import Path

DELETED = 'deleted'


def describe_content(path: Path) -> str:
    if not path.is_file():
        return DELETED

    return str(pygit2.hash(path.read_bytes()))


class WorktreeSnapshot(FrozenStruct, frozen=True):
    commit: str | None
    files: dict[str, str] = msgspec.field(default_factory=dict)

    def find_changed_paths(self, later: WorktreeSnapshot) -> set[str]:
        paths = self.files.keys() | later.files.keys()
        return {path for path in paths if self.files.get(path) != later.files.get(path)}
