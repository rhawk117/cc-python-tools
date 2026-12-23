"""What the working tree holds relative to HEAD at one moment.

A snapshot maps each path git reports as changed or untracked to the blob id of its
content, or to `deleted`. A path absent from a snapshot matches HEAD, so a later look can
tell an edit to a file that was already dirty from one that was not. `commit` names the HEAD
the snapshot was taken on, and is None in a repository with no commit yet.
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
