from typing import TYPE_CHECKING

import msgspec
import pygit2
import pytest
from hypothesis import example, given
from hypothesis import strategies as st
from test_harness.testing.repositories import SampleRepository
from worker_orchestration.adapters.repository import GitWorkspace
from worker_orchestration.services.findings.moved_files import follow_moved_files
from worker_orchestration.testing.findings import describe_module, move_files, move_stages
from worker_orchestration.testing.rescans import judged_records, scan_paths

if TYPE_CHECKING:
    from pathlib import Path

    from worker_orchestration.schemas.findings import FindingsRecord
    from worker_orchestration.testing.findings import MoveStage

SOURCE = 'src/demo/urls.py'
OTHER = 'src/demo/paths.py'
TARGET = 'src/demo/links.py'
NESTED_TARGET = 'src/moved/deep/urls.py'


def create_sample(folder: Path) -> tuple[SampleRepository, str]:
    sample = SampleRepository.create(folder.joinpath('repo'))
    files = {SOURCE: describe_module('urls'), OTHER: describe_module('paths')}
    commit = sample.commit_files('initial import', files)
    return sample, commit


def find_renames(sample: SampleRepository, commit: str) -> dict[str, str] | None:
    workspace = GitWorkspace.discover(sample.root)
    assert isinstance(workspace, GitWorkspace)
    return workspace.find_renames_since(commit)


def stage_path(sample: SampleRepository, path: str, stage: MoveStage) -> None:
    if stage == 'left':
        return

    index = sample.repository.index
    if sample.root.joinpath(path).is_file():
        index.add(path)

    if not sample.root.joinpath(path).is_file():
        index.remove(path)

    index.write()
    if stage == 'committed':
        sample.commit_files(f'change {path}', {})


def delete_file(folder: Path, stage: MoveStage) -> tuple[SampleRepository, str]:
    sample, commit = create_sample(folder)
    sample.root.joinpath(SOURCE).unlink()
    stage_path(sample, SOURCE, stage)
    return sample, commit


def copy_file(folder: Path, stage: MoveStage) -> tuple[SampleRepository, str]:
    sample, commit = create_sample(folder)
    sample.write_files({TARGET: describe_module('urls')})
    stage_path(sample, TARGET, stage)
    return sample, commit


def move_and_edit(
    folder: Path, target: str, stage: MoveStage, *, edited: bool
) -> tuple[SampleRepository, str]:
    sample, commit = create_sample(folder)
    move_files(sample, {SOURCE: target}, stage)
    if edited:
        sample.write_files({target: f'{describe_module("urls")}EXTRA = 1\n'})

    return sample, commit


def reuse_old_path(folder: Path, stage: MoveStage) -> tuple[SampleRepository, str]:
    sample, commit = create_sample(folder)
    move_files(sample, {SOURCE: TARGET}, stage)
    move_files(sample, {OTHER: SOURCE}, stage)
    return sample, commit


def write_at_old_path(folder: Path, stage: MoveStage) -> tuple[SampleRepository, str]:
    sample, commit = create_sample(folder)
    move_files(sample, {SOURCE: TARGET}, stage)
    sample.write_files({SOURCE: describe_module('names')})
    stage_path(sample, SOURCE, stage)
    return sample, commit


class TestFindRenamesSince:
    targets = st.sampled_from((TARGET, NESTED_TARGET))
    unknown_ids = st.one_of(
        st.from_regex(r'[0-9a-f]{40}', fullmatch=True),
        st.from_regex(r'no-such-[a-z]{1,8}', fullmatch=True),
    )

    @given(stage=move_stages, target=targets, edited=st.booleans())
    @example(stage='left', target=NESTED_TARGET, edited=True).via('untracked in a new folder')
    def test_a_moved_file_is_reported_from_its_old_path_to_its_new_one(
        self,
        tmp_path_factory: pytest.TempPathFactory,
        *,
        stage: MoveStage,
        target: str,
        edited: bool,
    ) -> None:
        folder = tmp_path_factory.mktemp('move')
        sample, commit = move_and_edit(folder, target, stage, edited=edited)
        assert find_renames(sample, commit) == {SOURCE: target}

    @given(stage=move_stages)
    def test_a_file_that_takes_the_old_path_of_another_is_reported_too(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample, commit = reuse_old_path(tmp_path_factory.mktemp('reuse'), stage)
        assert find_renames(sample, commit) == {SOURCE: TARGET, OTHER: SOURCE}

    @given(stage=move_stages)
    def test_new_content_at_the_old_path_does_not_hide_the_move(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample, commit = write_at_old_path(tmp_path_factory.mktemp('refill'), stage)
        assert find_renames(sample, commit) == {SOURCE: TARGET}

    @given(stage=move_stages)
    def test_a_deletion_is_no_rename(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample, commit = delete_file(tmp_path_factory.mktemp('delete'), stage)
        assert find_renames(sample, commit) == {}

    @given(stage=move_stages)
    def test_a_copy_is_no_rename(
        self, tmp_path_factory: pytest.TempPathFactory, *, stage: MoveStage
    ) -> None:
        sample, commit = copy_file(tmp_path_factory.mktemp('copy'), stage)
        assert find_renames(sample, commit) == {}

    @given(commit=unknown_ids)
    @example(commit=str(pygit2.hash(describe_module('urls').encode()))).via('a file, not a commit')
    def test_an_id_that_names_no_commit_has_no_renames(
        self, tmp_path_factory: pytest.TempPathFactory, *, commit: str
    ) -> None:
        sample, _ = create_sample(tmp_path_factory.mktemp('unknown'))
        assert find_renames(sample, commit) is None


@pytest.fixture(scope='module')
def unrelated_workspace(tmp_path_factory: pytest.TempPathFactory) -> GitWorkspace:
    sample, _ = create_sample(tmp_path_factory.mktemp('unrelated'))
    workspace = GitWorkspace.discover(sample.root)
    assert isinstance(workspace, GitWorkspace)
    return workspace


class TestFollowMovedFiles:
    unusable_commits = st.one_of(st.none(), st.from_regex(r'[0-9a-f]{40}', fullmatch=True))
    earlier_moves = st.dictionaries(
        st.sampled_from(('src/old/a.py', 'src/old/b.py')), st.sampled_from(scan_paths)
    )

    @given(record=judged_records(), commit=unusable_commits, earlier=earlier_moves)
    def test_a_record_without_a_usable_commit_is_returned_unchanged(
        self,
        unrelated_workspace: GitWorkspace,
        *,
        record: FindingsRecord,
        commit: str | None,
        earlier: dict[str, str],
    ) -> None:
        recorded = msgspec.structs.replace(record, commit=commit, uncommitted_renames=earlier)
        assert follow_moved_files(recorded, unrelated_workspace) == recorded
