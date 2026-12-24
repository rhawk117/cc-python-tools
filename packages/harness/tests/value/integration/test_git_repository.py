from contextlib import suppress
from typing import TYPE_CHECKING

import pygit2
import pytest
from test_harness.adapters.repository import GitRepository
from test_harness.core.exception import (
    CarryChangesError,
    UnknownRevisionError,
    WorktreeCreationError,
)
from test_harness.schemas.config import SuitePaths
from test_harness.testing.repositories import SampleRepository

if TYPE_CHECKING:
    from pathlib import Path

    from test_harness.adapters.repository import FixCommit


@pytest.fixture
def sample(tmp_path: Path) -> SampleRepository:
    repository = SampleRepository.create(tmp_path.joinpath('repo'))
    repository.commit_files(
        'initial import',
        {
            'lib.py': 'def at_most(a, b):\n    return a < b\n',
            'tests/test_lib.py': 'x = 1\n',
        },
    )
    return repository


class TestScratchCreation:
    @pytest.fixture
    def blocked(self, sample: SampleRepository) -> SampleRepository:
        sample.lose_content('tests/test_lib.py')
        return sample

    def list_git_files(self, sample: SampleRepository) -> set[Path]:
        return set(sample.root.joinpath('.git').rglob('*'))

    def test_a_worktree_that_cannot_be_created_is_reported(self, blocked: SampleRepository) -> None:
        with (
            pytest.raises(WorktreeCreationError),
            blocked.git.scratch_worktree(carry_working_changes=True),
        ):
            pass

    @pytest.mark.regression
    def test_a_worktree_that_cannot_be_created_leaves_no_branch(
        self, blocked: SampleRepository
    ) -> None:
        with (
            suppress(WorktreeCreationError),
            blocked.git.scratch_worktree(carry_working_changes=True),
        ):
            pass
        assert set(blocked.repository.branches.local) == {'main'}

    @pytest.mark.regression
    def test_the_git_folder_of_the_project_is_not_written(self, sample: SampleRepository) -> None:
        before = self.list_git_files(sample)
        with sample.git.scratch_worktree(carry_working_changes=True):
            during = self.list_git_files(sample)
        assert during == before

    def test_a_linked_worktree_has_a_scratch_checkout_too(
        self, sample: SampleRepository, tmp_path: Path
    ) -> None:
        linked = tmp_path.joinpath('linked')
        sample.repository.add_worktree('linked', str(linked))
        git = GitRepository(repository=pygit2.Repository(str(linked)))
        with git.scratch_worktree(carry_working_changes=True) as worktree:
            library = worktree.root.joinpath('lib.py').read_text(encoding='utf-8')
        assert library.startswith('def at_most')


class TestScratchWorktree:
    @pytest.fixture
    def edited(self, sample: SampleRepository) -> SampleRepository:
        sample.write_files({
            'lib.py': 'EDITED = True\n',
            'tests/test_new.py': 'NEW = True\n',
        })
        return sample

    @pytest.fixture
    def binary_edit(self, sample: SampleRepository) -> SampleRepository:
        sample.commit_bytes('add asset', 'asset.bin', bytes(range(256)))
        sample.root.joinpath('asset.bin').write_bytes(bytes(reversed(range(256))))
        sample.write_files({'lib.py': 'EDITED = True\n'})
        return sample

    def test_carries_uncommitted_and_untracked_changes(self, edited: SampleRepository) -> None:
        with edited.git.scratch_worktree(carry_working_changes=True) as worktree:
            library = worktree.root.joinpath('lib.py').read_text(encoding='utf-8')
            untracked = worktree.root.joinpath('tests/test_new.py').read_text(encoding='utf-8')
        assert library == 'EDITED = True\n'
        assert untracked == 'NEW = True\n'

    def test_starts_from_head_when_not_carrying(self, edited: SampleRepository) -> None:
        with edited.git.scratch_worktree(carry_working_changes=False) as worktree:
            library = worktree.root.joinpath('lib.py').read_text(encoding='utf-8')
        assert library.startswith('def at_most')

    def test_uncarriable_changes_are_reported_and_cleaned_up(
        self, binary_edit: SampleRepository
    ) -> None:
        with (
            pytest.raises(CarryChangesError),
            binary_edit.git.scratch_worktree(carry_working_changes=True),
        ):
            pass
        assert not binary_edit.repository.list_worktrees()

    def test_leaves_no_worktree_or_branch_behind(self, sample: SampleRepository) -> None:
        with sample.git.scratch_worktree(carry_working_changes=True) as worktree:
            worktree.root.joinpath('lib.py').write_text('BROKEN\n', encoding='utf-8')
        assert not sample.repository.list_worktrees()
        assert set(sample.repository.branches.local) == {'main'}
        assert sample.root.joinpath('lib.py').read_text(encoding='utf-8').startswith('def')

    def test_mirror_maps_a_repository_path_into_the_worktree(
        self, sample: SampleRepository
    ) -> None:
        with sample.git.scratch_worktree(carry_working_changes=False) as worktree:
            mirrored = worktree.mirror(sample.root.joinpath('tests', 'test_lib.py'))
            assert mirrored == worktree.root.joinpath('tests', 'test_lib.py')


class TestFixCommits:
    suite = SuitePaths()

    @pytest.fixture
    def inclusive_fix(self, sample: SampleRepository) -> FixCommit:
        sample.commit_files(
            'fix: inclusive bound',
            {
                'lib.py': 'def at_most(a, b):\n    return a <= b\n',
                'tests/test_lib.py': 'x = 2\n',
            },
        )
        [fix] = sample.git.find_fix_commits('^fix', limit=5)
        return fix

    @pytest.fixture
    def tests_only_fix(self, sample: SampleRepository) -> FixCommit:
        sample.commit_files('fix: stronger test', {'tests/test_lib.py': 'x = 3\n'})
        [fix] = sample.git.find_fix_commits('^fix', limit=5)
        return fix

    @pytest.fixture
    def documented(self, sample: SampleRepository) -> SampleRepository:
        sample.commit_files('docs: readme', {'README.md': 'hello\n'})
        return sample

    def test_reverse_patch_skips_test_files(
        self, sample: SampleRepository, inclusive_fix: FixCommit
    ) -> None:
        patch = sample.git.reverse_source_patch(inclusive_fix, self.suite)
        assert '-    return a <= b' in patch
        assert 'tests/test_lib.py' not in patch

    def test_tests_only_commit_has_no_source_patch(
        self, sample: SampleRepository, tests_only_fix: FixCommit
    ) -> None:
        assert not sample.git.reverse_source_patch(tests_only_fix, self.suite)

    def test_search_skips_unrelated_commits(self, documented: SampleRepository) -> None:
        assert not documented.git.find_fix_commits('^fix', limit=5)

    def test_unknown_revision_is_reported(self, sample: SampleRepository) -> None:
        assert isinstance(sample.git.resolve_commit('no-such-ref'), UnknownRevisionError)
