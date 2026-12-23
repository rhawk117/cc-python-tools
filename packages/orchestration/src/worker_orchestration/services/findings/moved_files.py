"""Brings a recorded scan up to date with the files git sees as renamed since it was made.

Each recorded path is traced through the path its file had in the recorded commit, so a
file is followed however often it moves before a commit, and back when a move is undone.
A record without a commit, or with one the repository does not have, is left as it is.
"""

from dataclasses import dataclass
from itertools import chain
from operator import attrgetter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from worker_orchestration.adapters.repository import GitWorkspace
    from worker_orchestration.schemas.findings import FindingsRecord


@dataclass(slots=True, kw_only=True, frozen=True)
class RecordedPath:
    path: str
    is_present: bool


def locate_recorded_path(root: Path, path: str) -> RecordedPath:
    return RecordedPath(path=path, is_present=root.joinpath(path).is_file())


def list_recorded_paths(record: FindingsRecord) -> frozenset[str]:
    return frozenset(
        chain(
            record.scope,
            record.test_paths,
            record.instruction_files,
            chain.from_iterable(record.instruction_files.values()),
            map(attrgetter('path'), record.findings),
        )
    )


def trace_path(
    recorded: RecordedPath, sources: Mapping[str, str], renames: Mapping[str, str]
) -> str:
    source = sources.get(recorded.path, recorded.path)
    if renamed := renames.get(source):
        return renamed

    if recorded.is_present:
        return recorded.path

    return source


def find_uncommitted_renames(workspace: GitWorkspace, head_commit: str | None) -> dict[str, str]:
    if head_commit is None:
        return {}

    return workspace.find_renames_since(head_commit) or {}


def follow_moved_files(record: FindingsRecord, workspace: GitWorkspace) -> FindingsRecord:
    if record.commit is None:
        return record

    renames = workspace.find_renames_since(record.commit)
    if renames is None:
        return record

    sources = {target: source for source, target in record.uncommitted_renames.items()}
    recorded_paths = (
        locate_recorded_path(workspace.root, path) for path in list_recorded_paths(record)
    )
    moves = {recorded.path: trace_path(recorded, sources, renames) for recorded in recorded_paths}
    head_commit = workspace.head_commit
    uncommitted_renames = find_uncommitted_renames(workspace, head_commit)
    return record.follow_renames(moves, head_commit, uncommitted_renames)
